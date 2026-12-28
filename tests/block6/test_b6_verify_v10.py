"""Tests for tools/b6_verify.py V10 AST gate (CL D-2 ruling)."""
from __future__ import annotations

import importlib.util
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]


def _load_b6_verify():
    spec = importlib.util.spec_from_file_location("b6_verify_v10_mod", ROOT / "tools" / "b6_verify.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_b6_verify_v10_catches_same_live_replay_digest_expr() -> None:
    mod = _load_b6_verify()
    bad_src = (
        "def run_fake(dig):\n"
        "    run_t0(live_state_digest=dig, replay_1_digest=dig, replay_2_digest=dig)\n"
    )
    hits = mod._v10_scan_source(bad_src, "src/sclass/cli/fake.py")
    assert hits == [
        ("src/sclass/cli/fake.py", 2, "SAME_LIVE_REPLAY_EXPR:live_state_digest==replay_1_digest"),
        ("src/sclass/cli/fake.py", 2, "SAME_LIVE_REPLAY_EXPR:live_state_digest==replay_2_digest"),
    ], hits


def test_b6_verify_v10_catches_authoritative_existence_only_check() -> None:
    mod = _load_b6_verify()
    bad_src = (
        "def cmd_fake(auth_path, mode):\n"
        "    if mode == 'AUTHORITATIVE' and not auth_path.is_file():\n"
        "        raise SystemExit(2)\n"
    )
    hits = mod._v10_scan_source(bad_src, "src/sclass/cli/fake.py")
    assert hits == [
        ("src/sclass/cli/fake.py", 1, "AUTH_EXISTENCE_ONLY:cmd_fake"),
    ], hits


def test_b6_verify_v10_allows_real_derived_digests_and_validated_authority() -> None:
    mod = _load_b6_verify()
    good_src = (
        "def cmd_real(auth_path, mode):\n"
        "    if mode == 'AUTHORITATIVE' and not auth_path.is_file():\n"
        "        raise SystemExit(2)\n"
        "    auth = validate_t0_authority_bundle(auth_path, expected_mode=mode)\n"
        "    run_t0(live_state_digest=live_d, replay_1_digest=rep1_d, replay_2_digest=rep2_d, authority=auth)\n"
    )
    hits = mod._v10_scan_source(good_src, "src/sclass/cli/real.py")
    assert hits == [], hits


def test_b6_verify_v10_passes_on_live_repo_targets() -> None:
    mod = _load_b6_verify()
    mod.fails.clear()
    mod.v10_no_fake_t0_or_replay()
    assert mod.fails == [], mod.fails


def test_b6_verify_v10_forbids_legacy_run_t0_vertical_slice() -> None:
    mod = _load_b6_verify()
    bad_src = (
        "from sclass.lifecycle.run import run_t0_vertical_slice\n"
        "def run_t0_vertical_slice():\n"
        "    return 1\n"
        "run_t0_vertical_slice()\n"
    )
    hits = sorted(h[2] for h in mod._v10_scan_source(bad_src, "src/sclass/lifecycle/fake.py"))
    assert hits == [
        "FORBIDDEN_LEGACY_FUNC:run_t0_vertical_slice",
        "FORBIDDEN_LEGACY_IMPORT:run_t0_vertical_slice",
        "FORBIDDEN_LEGACY_REF:run_t0_vertical_slice",
    ], hits
    bad_attr = "mod.run_t0_vertical_slice()\n"
    assert [h[2] for h in mod._v10_scan_source(bad_attr, "tools/fake.py")] == [
        "FORBIDDEN_LEGACY_ATTR:run_t0_vertical_slice",
    ]
