"""X3 Session S3: Exact-outcome mutation-kill & branch-closure tests for sclass.qualification.facts."""
from __future__ import annotations

import importlib.util
import os
import pathlib
import subprocess
import sys

import pytest

from sclass.qualification import facts

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
MOD_PATH = REPO_ROOT / "src" / "sclass" / "qualification" / "facts.py"
SHA_1 = "1" * 64
COMMIT_40 = "a" * 40


def _valid_row(**overrides: object) -> dict[str, object]:
    row: dict[str, object] = {
        "tool_id": "demo-tool",
        "source_url": "https://github.com/example/demo",
        "retrieved_at": "2026-12-20",
        "repo": "example/demo",
        "tag_or_commit": f"v1.2.3@{COMMIT_40}",
        "license_spdx": "MIT",
        "obligations": ["MIT attribution"],
        "publisher": "example-org",
        "advisories": {"count": 0, "items": []},
        "archived": False,
        "first_release_date": "2023-01-01",
        "release_date": "2026-12-01",
        "version": "1.2.3",
        "lock_hashes": {"demo": SHA_1},
    }
    row.update(overrides)
    return row


def test_facts_import_time_constants_and_probe() -> None:
    expected_req = frozenset({
        "source_url", "retrieved_at", "repo", "tag_or_commit", "license_spdx",
        "obligations", "publisher", "advisories", "archived",
        "first_release_date", "release_date", "version", "lock_hashes",
    })
    assert facts.REQUIRED_FACTS_FIELDS == expected_req
    assert "MIT" in facts.PERMISSIVE_SPDX_IDS and "BlueOak-1.0.0" in facts.PERMISSIVE_SPDX_IDS
    assert "MPL-2.0" in facts.WEAK_COPYLEFT_SPDX_IDS and "CDDL-1.0" in facts.WEAK_COPYLEFT_SPDX_IDS
    assert "GPL-3.0" in facts.STRONG_COPYLEFT_SPDX_IDS and "AGPL-3.0-or-later" in facts.STRONG_COPYLEFT_SPDX_IDS
    assert facts.FactsVerdict.VERIFIED.value == "VERIFIED"
    assert facts.FactsVerdict.UNVERIFIED.value == "UNVERIFIED"
    assert facts.FactsVerdict.BLOCKED.value == "BLOCKED"

    env = dict(os.environ)
    src_path = str(REPO_ROOT / "src")
    env["PYTHONPATH"] = f"{src_path}{os.pathsep}{env['PYTHONPATH']}" if env.get("PYTHONPATH") else src_path
    code = (
        "import sclass.qualification.facts as f\n"
        f"assert f.REQUIRED_FACTS_FIELDS == {expected_req!r}\n"
        f"assert f.PERMISSIVE_SPDX_IDS == {facts.PERMISSIVE_SPDX_IDS!r}\n"
        f"assert f.WEAK_COPYLEFT_SPDX_IDS == {facts.WEAK_COPYLEFT_SPDX_IDS!r}\n"
        f"assert f.STRONG_COPYLEFT_SPDX_IDS == {facts.STRONG_COPYLEFT_SPDX_IDS!r}\n"
        "assert f.FactsVerdict.VERIFIED.value == 'VERIFIED'\n"
        "assert f.FactsVerdict.UNVERIFIED.value == 'UNVERIFIED'\n"
        "assert f.FactsVerdict.BLOCKED.value == 'BLOCKED'\n"
        f"assert f._COMMIT_SHA40_RE.search('v1@{'a'*40}').group(1) == '{'a'*40}'\n"
        f"assert f._COMMIT_SHA256_RE.search('sha256:{'b'*64}').group(1) == '{'b'*64}'\n"
        "assert f._VERSION_RE.match('v1.2.3').groups() == ('1', '2', '3')\n"
    )
    proc = subprocess.run([sys.executable, "-B", "-c", code], cwd=str(REPO_ROOT), env=env, capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"{proc.stdout}\n{proc.stderr}"

    probe_name = "_sclass_facts_cov_probe"
    spec = importlib.util.spec_from_file_location(probe_name, MOD_PATH)
    assert spec is not None and spec.loader is not None
    probe = importlib.util.module_from_spec(spec)
    sys.modules[probe_name] = probe
    try:
        import inspect
        spec.loader.exec_module(probe)
        assert probe.REQUIRED_FACTS_FIELDS == expected_req
        expected_perm = frozenset({
            "MIT", "MIT-0", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "ISC",
            "Unlicense", "CC0-1.0", "PSF-2.0", "Python-2.0", "0BSD", "Zlib",
            "BSL-1.0", "Artistic-2.0", "BlueOak-1.0.0",
        })
        expected_weak = frozenset({
            "MPL-2.0", "LGPL-2.0-only", "LGPL-2.0-or-later", "LGPL-2.1-only",
            "LGPL-2.1-or-later", "LGPL-3.0-only", "LGPL-3.0-or-later",
            "EPL-1.0", "EPL-2.0", "CDDL-1.0",
        })
        expected_strong = frozenset({
            "GPL-2.0", "GPL-2.0-only", "GPL-2.0-or-later", "GPL-3.0",
            "GPL-3.0-only", "GPL-3.0-or-later", "AGPL-3.0", "AGPL-3.0-only",
            "AGPL-3.0-or-later",
        })
        assert probe.PERMISSIVE_SPDX_IDS == expected_perm
        assert probe.WEAK_COPYLEFT_SPDX_IDS == expected_weak
        assert probe.STRONG_COPYLEFT_SPDX_IDS == expected_strong
        assert probe.FactsVerificationResult.__dataclass_params__.frozen is True
        assert inspect.signature(probe.verify_facts_row).parameters["freshness_days"].default == 30
        assert inspect.signature(probe.ingest_facts_rows).parameters["freshness_days"].default == 30
    finally:
        sys.modules.pop(probe_name, None)


def test_parse_spdx_expression_all_branches() -> None:
    assert facts.parse_spdx_expression(None) == ("UNKNOWN", ())
    assert facts.parse_spdx_expression("   ") == ("UNKNOWN", ())
    assert facts.parse_spdx_expression("()") == ("UNKNOWN", ())
    assert facts.parse_spdx_expression("AND MIT") == ("UNKNOWN", ())
    assert facts.parse_spdx_expression("AND") == ("UNKNOWN", ())
    assert facts.parse_spdx_expression("OR") == ("UNKNOWN", ())
    assert facts.parse_spdx_expression("WITH") == ("UNKNOWN", ())
    assert facts.parse_spdx_expression("OR MIT") == ("UNKNOWN", ())
    assert facts.parse_spdx_expression("WITH MIT") == ("UNKNOWN", ())
    assert facts.parse_spdx_expression("MIT BSD-2-Clause") == ("UNKNOWN", ())
    assert facts.parse_spdx_expression("MIT AND") == ("UNKNOWN", ())
    assert facts.parse_spdx_expression("MIT FOO GPL-3.0") == ("UNKNOWN", ())
    assert facts.parse_spdx_expression("FOO-1.0") == ("UNKNOWN", ("FOO-1.0",))
    assert facts.parse_spdx_expression("(MIT AND GPL-3.0)") == ("STRONG_COPYLEFT", ("MIT", "GPL-3.0"))
    assert facts.parse_spdx_expression("(GPL-3.0 OR MIT)") == ("PERMISSIVE", ("GPL-3.0", "MIT"))
    assert facts.parse_spdx_expression("MIT AND MPL-2.0") == ("WEAK_COPYLEFT", ("MIT", "MPL-2.0"))
    assert facts.parse_spdx_expression("(MIT)AND(Apache-2.0)") == ("PERMISSIVE", ("MIT", "Apache-2.0"))
    assert facts.parse_spdx_expression("((()))") == ("UNKNOWN", ())


def test_verify_facts_row_all_branches_and_boundaries() -> None:
    # _canonical_json sort_keys & compact separators (kills M0055, M0056, M0057)
    r_d1 = facts.verify_facts_row(_valid_row(obligations=["a"]), as_of="2026-12-23")
    r_d2 = facts.verify_facts_row({k: v for k, v in reversed(list(_valid_row(obligations=["a"]).items()))}, as_of="2026-12-23")
    assert r_d1.facts_digest == r_d2.facts_digest
    assert facts._canonical_digest({"b": 1, "a": 2}) == __import__("hashlib").sha256(b'{"a":2,"b":1}').hexdigest()

    # Invalid row type
    r_bad = facts.verify_facts_row("not-mapping", as_of="2026-12-23")  # type: ignore[arg-type]
    assert (r_bad.tool_id, r_bad.verdict, r_bad.reasons, r_bad.tier_eligibility, r_bad.license_class) == (
        "<invalid>", facts.FactsVerdict.BLOCKED, ("INVALID_ROW_TYPE",), "NONE", "UNKNOWN"
    )

    # tool_id fallback to repo then <unknown> (and reject empty-string key injection, kills M0183)
    r_repo = facts.verify_facts_row(_valid_row(tool_id=None, **{"": "EVIL"}), as_of="2026-12-23")
    assert r_repo.tool_id == "example/demo"
    r_unk = facts.verify_facts_row(_valid_row(tool_id="", repo="  "), as_of="2026-12-23")
    assert r_unk.tool_id == "<unknown>"

    # Invalid freshness_days (plus boundary freshness_days=1 valid!)
    for fd in (0, -1, True):
        r_fd = facts.verify_facts_row(_valid_row(), as_of="2026-12-23", freshness_days=fd)  # type: ignore[arg-type]
        assert r_fd.reasons == ("INVALID_FRESHNESS_WINDOW",)
        assert r_fd.verdict == facts.FactsVerdict.BLOCKED
        assert r_fd.tier_eligibility == "NONE"
        assert r_fd.license_class == "UNKNOWN"
    assert facts.verify_facts_row(_valid_row(retrieved_at="2026-12-22"), as_of="2026-12-23", freshness_days=1).verdict == facts.FactsVerdict.VERIFIED

    # Invalid as_of date & default as_of=None
    r_asof = facts.verify_facts_row(_valid_row(), as_of="not-a-date")
    assert r_asof.reasons == ("INVALID_AS_OF_DATE",)
    assert r_asof.tier_eligibility == "NONE" and r_asof.license_class == "UNKNOWN"
    r_none_asof = facts.verify_facts_row(_valid_row(retrieved_at="2026-12-23", release_date="2026-12-01"), as_of=None)
    assert r_none_asof.verdict == facts.FactsVerdict.VERIFIED

    # All optional bool control flags invalid type
    for ob in ("isolated", "never_authority", "identity_mismatch", "binary_only"):
        r_ob = facts.verify_facts_row(_valid_row(**{ob: "yes"}), as_of="2026-12-23")
        assert f"INVALID_FIELD_TYPE:{ob}" in r_ob.reasons

    # Missing archived/obligations/advisories/lock_hashes/license_spdx/retrieved_at/first_release_date/release_date (exact reasons tuples)
    for mk in ("archived", "obligations", "advisories", "lock_hashes", "license_spdx", "retrieved_at", "first_release_date", "release_date"):
        missing_row = {k: v for k, v in _valid_row().items() if k != mk}
        r_mk = facts.verify_facts_row(missing_row, as_of="2026-12-23")
        assert r_mk.reasons == (f"MISSING_FIELD:{mk}",)
        if mk == "license_spdx":
            assert r_mk.license_class == "UNKNOWN"
    for nk in ("obligations", "advisories", "lock_hashes"):
        r_nk = facts.verify_facts_row(_valid_row(**{nk: None}), as_of="2026-12-23")
        assert r_nk.reasons == (f"MISSING_FIELD:{nk}",)
    assert "INVALID_OR_EMPTY_FIELD:license_spdx" in facts.verify_facts_row(_valid_row(license_spdx="  "), as_of="2026-12-23").reasons
    assert "INVALID_OR_EMPTY_FIELD:retrieved_at" in facts.verify_facts_row(_valid_row(retrieved_at="  "), as_of="2026-12-23").reasons
    assert "INVALID_OR_EMPTY_FIELD:first_release_date" in facts.verify_facts_row(_valid_row(first_release_date="  "), as_of="2026-12-23").reasons
    assert "INVALID_OR_EMPTY_FIELD:release_date" in facts.verify_facts_row(_valid_row(release_date="  "), as_of="2026-12-23").reasons

    # Bad scalar string, bad source URL, archived=True, archived=1
    assert "INVALID_OR_EMPTY_FIELD:publisher" in facts.verify_facts_row(_valid_row(publisher="  "), as_of="2026-12-23").reasons
    assert "INVALID_SOURCE_URL" in facts.verify_facts_row(_valid_row(source_url="ftp://x"), as_of="2026-12-23").reasons
    assert "REPO_ARCHIVED" in facts.verify_facts_row(_valid_row(archived=True), as_of="2026-12-23").reasons
    assert "INVALID_FIELD_TYPE:archived" in facts.verify_facts_row(_valid_row(archived=1), as_of="2026-12-23").reasons

    # Obligations: str ok, blank str bad, list with non-str bad, empty list bad
    assert facts.verify_facts_row(_valid_row(obligations="Keep MIT"), as_of="2026-12-23").obligations == ("Keep MIT",)
    assert "INVALID_OR_EMPTY_FIELD:obligations" in facts.verify_facts_row(_valid_row(obligations=" "), as_of="2026-12-23").reasons
    assert "INVALID_FIELD_TYPE:obligations" in facts.verify_facts_row(_valid_row(obligations=["ok", 1]), as_of="2026-12-23").reasons
    assert "INVALID_OR_EMPTY_FIELD:obligations" in facts.verify_facts_row(_valid_row(obligations=[]), as_of="2026-12-23").reasons

    # Advisories: empty, missing count keys, gh/osv keys, negative count, bad items type, count>0, items non-empty
    assert "INVALID_OR_EMPTY_FIELD:advisories" in facts.verify_facts_row(_valid_row(advisories={}), as_of="2026-12-23").reasons
    assert "INVALID_ADVISORIES_SCHEMA" in facts.verify_facts_row(_valid_row(advisories={"foo": 1}), as_of="2026-12-23").reasons
    assert facts.verify_facts_row(_valid_row(advisories={"gh": 0}), as_of="2026-12-23").verdict == facts.FactsVerdict.VERIFIED
    assert facts.verify_facts_row(_valid_row(advisories={"osv": 0}), as_of="2026-12-23").verdict == facts.FactsVerdict.VERIFIED
    assert "ADVISORIES_PRESENT" in facts.verify_facts_row(_valid_row(advisories={"gh": 1}), as_of="2026-12-23").reasons
    assert "ADVISORIES_PRESENT" in facts.verify_facts_row(_valid_row(advisories={"osv": 1}), as_of="2026-12-23").reasons
    assert "INVALID_ADVISORIES_SCHEMA" in facts.verify_facts_row(_valid_row(advisories={"count": -1}), as_of="2026-12-23").reasons
    assert "INVALID_ADVISORIES_SCHEMA" in facts.verify_facts_row(_valid_row(advisories={"count": 0, "items": "bad"}), as_of="2026-12-23").reasons
    assert "ADVISORIES_PRESENT" in facts.verify_facts_row(_valid_row(advisories={"count": 1, "items": []}), as_of="2026-12-23").reasons
    assert "ADVISORIES_PRESENT" in facts.verify_facts_row(_valid_row(advisories={"count": 0, "items": ["CVE-1"]}), as_of="2026-12-23").reasons

    # lock_hashes empty, bad value, missing requirement, existing requirement with bad hash
    assert "INCOMPLETE_LOCK_HASHES" in facts.verify_facts_row(_valid_row(lock_hashes={}), as_of="2026-12-23").reasons
    assert "INCOMPLETE_LOCK_HASHES" in facts.verify_facts_row(_valid_row(lock_hashes={"demo": "0" * 64}), as_of="2026-12-23").reasons
    assert "INCOMPLETE_LOCK_HASHES" in facts.verify_facts_row(_valid_row(), as_of="2026-12-23", requirements=["demo", "extra"]).reasons
    assert "INCOMPLETE_LOCK_HASHES" in facts.verify_facts_row(_valid_row(lock_hashes={"other": SHA_1, "demo": "bad"}), as_of="2026-12-23", requirements=["demo"]).reasons
    assert facts.verify_facts_row(_valid_row(), as_of="2026-12-23", requirements=["demo"]).verdict == facts.FactsVerdict.VERIFIED

    # Commit pin: zero sha40 rejected, valid sha256 accepted, zero sha256 rejected
    assert "UNPINNED_COMMIT" in facts.verify_facts_row(_valid_row(tag_or_commit="v1@" + "0" * 40), as_of="2026-12-23").reasons
    r_c64 = facts.verify_facts_row(_valid_row(tag_or_commit="sha256:" + "b" * 64), as_of="2026-12-23")
    assert r_c64.verdict == facts.FactsVerdict.VERIFIED
    assert r_c64.immutable_commit == "sha256:" + "b" * 64
    assert "UNPINNED_COMMIT" in facts.verify_facts_row(_valid_row(tag_or_commit="sha256:" + "0" * 64), as_of="2026-12-23").reasons

    # SPDX branches: UNKNOWN, STRONG_COPYLEFT isolated/unisolated, WEAK_COPYLEFT
    assert "UNKNOWN_SPDX" in facts.verify_facts_row(_valid_row(license_spdx="NOPE"), as_of="2026-12-23").reasons
    r_sc_ok = facts.verify_facts_row(_valid_row(license_spdx="GPL-3.0 AND MIT", isolated=True), as_of="2026-12-23")
    assert "STRONG_COPYLEFT_ISOLATED" in r_sc_ok.reasons and r_sc_ok.verdict == facts.FactsVerdict.UNVERIFIED
    assert r_sc_ok.tier_eligibility == "L2"
    assert r_sc_ok.obligations == ("MIT attribution", "Isolated execution required for GPL-3.0, MIT")
    assert "STRONG_COPYLEFT_UNISOLATED" in facts.verify_facts_row(_valid_row(license_spdx="GPL-3.0", isolated=False), as_of="2026-12-23").reasons
    r_wc = facts.verify_facts_row(_valid_row(license_spdx="MPL-2.0 AND MIT"), as_of="2026-12-23")
    assert "WEAK_COPYLEFT_OBLIGATIONS" in r_wc.reasons
    assert r_wc.obligations == ("MIT attribution", "Weak-copyleft compliance review required for MPL-2.0, MIT")

    # Date checks: invalid format, future date, exact boundary 730d & 365d
    assert "INVALID_DATE:retrieved_at" in facts.verify_facts_row(_valid_row(retrieved_at="bad"), as_of="2026-12-23").reasons
    assert "INVALID_DATE:retrieved_at" in facts.verify_facts_row(_valid_row(retrieved_at="2026-02-30"), as_of="2026-12-23").reasons
    assert "FUTURE_RETRIEVED_AT" in facts.verify_facts_row(_valid_row(retrieved_at="2026-12-24"), as_of="2026-12-23").reasons
    assert "FACTS_STALE" in facts.verify_facts_row(_valid_row(retrieved_at="2026-11-22"), as_of="2026-12-23", freshness_days=30).reasons
    assert facts.verify_facts_row(_valid_row(retrieved_at="2026-11-23"), as_of="2026-12-23", freshness_days=30).verdict == facts.FactsVerdict.VERIFIED
    assert "INVALID_DATE:first_release_date" in facts.verify_facts_row(_valid_row(first_release_date="bad"), as_of="2026-12-23").reasons
    assert "INVALID_DATE:first_release_date" in facts.verify_facts_row(_valid_row(first_release_date="2026-12-24"), as_of="2026-12-23").reasons
    # Exact 730 days boundary + age_since_first == 0 boundary (kills M0461)
    assert facts.verify_facts_row(_valid_row(first_release_date="2026-12-23"), as_of="2026-12-23").reasons == ("AGE_BELOW_2_YEARS",)
    assert facts.verify_facts_row(_valid_row(first_release_date="2024-12-23"), as_of="2026-12-23").verdict == facts.FactsVerdict.VERIFIED
    assert "AGE_BELOW_2_YEARS" in facts.verify_facts_row(_valid_row(first_release_date="2024-12-24"), as_of="2026-12-23").reasons
    assert "INVALID_DATE:release_date" in facts.verify_facts_row(_valid_row(release_date="bad"), as_of="2026-12-23").reasons
    assert "INVALID_DATE:release_date" in facts.verify_facts_row(_valid_row(release_date="2026-12-24"), as_of="2026-12-23").reasons
    # Exact 365 days boundary
    assert facts.verify_facts_row(_valid_row(release_date="2025-12-23"), as_of="2026-12-23").verdict == facts.FactsVerdict.VERIFIED
    assert "NO_RECENT_RELEASE_12M" in facts.verify_facts_row(_valid_row(release_date="2025-12-22"), as_of="2026-12-23").reasons

    # Invalid version, version < 1.0, identity_mismatch, never_authority
    r_iv = facts.verify_facts_row(_valid_row(version="latest"), as_of="2026-12-23")
    assert "INVALID_VERSION" in r_iv.reasons and r_iv.tier_eligibility == "NONE"
    r_v0 = facts.verify_facts_row(_valid_row(version="0.9.0"), as_of="2026-12-23")
    assert "VERSION_BELOW_1_0" in r_v0.reasons and r_v0.tier_eligibility == "L1_ONLY"
    assert facts.verify_facts_row(_valid_row(), as_of="2026-12-23").tier_eligibility == "L2"
    assert "IDENTITY_MISMATCH" in facts.verify_facts_row(_valid_row(identity_mismatch=True), as_of="2026-12-23").reasons
    r_na = facts.verify_facts_row(_valid_row(never_authority=True), as_of="2026-12-23")
    assert "NEVER_AUTHORITY_TOOL" in r_na.reasons and r_na.tier_eligibility == "L1_ONLY"

    # ingest_facts_rows
    with pytest.raises(ValueError, match="non-empty list or tuple"):
        facts.ingest_facts_rows([])
    out = facts.ingest_facts_rows([_valid_row()], as_of="2026-12-23")
    assert len(out) == 1 and out[0].verdict == facts.FactsVerdict.VERIFIED
