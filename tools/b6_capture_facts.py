#!/usr/bin/env python3
"""Block 6 PR 6b-1 / 6b-2: Live engine facts capture and --require-hashes lock generator.

Captures raw PyPI JSON and GitHub repository/release JSON + SHA-256 digests under
``product/qualification/facts/<engine>/`` and writes pinned ``--require-hashes``
lockfiles under ``product/qualification/locks/<engine>.txt``.

Never modifies ``product/qualification/qualified_adapters.json`` (L21).
Any cell that cannot be verified from live metadata is recorded as ``UNVERIFIED`` (L22).
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
FACTS_DIR = REPO_ROOT / "product" / "qualification" / "facts"
LOCKS_DIR = REPO_ROOT / "product" / "qualification" / "locks"

ENGINES: List[Dict[str, Any]] = [
    {"engine": "jsonschema", "kind": "pypi", "pypi": "jsonschema", "repo": "python-jsonschema/jsonschema", "category": "schema validators", "level": "L1/UNQUALIFIED-CANDIDATE"},
    {"engine": "pytest", "kind": "pypi", "pypi": "pytest", "repo": "pytest-dev/pytest", "category": "contract testers", "level": "L1/UNQUALIFIED-CANDIDATE"},
    {"engine": "coverage.py", "kind": "pypi", "pypi": "coverage", "repo": "coveragepy/coveragepy", "category": "contract testers", "level": "L1/UNQUALIFIED-CANDIDATE"},
    {"engine": "mypy", "kind": "pypi", "pypi": "mypy", "repo": "python/mypy", "category": "type checkers", "level": "L1/UNQUALIFIED-CANDIDATE"},
    {"engine": "bandit", "kind": "pypi", "pypi": "bandit", "repo": "PyCQA/bandit", "category": "security/supply-chain", "level": "L1/UNQUALIFIED-CANDIDATE"},
    {"engine": "pip-audit", "kind": "pypi", "pypi": "pip-audit", "repo": "pypa/pip-audit", "category": "security/supply-chain", "level": "L1/UNQUALIFIED-CANDIDATE"},
    {"engine": "cyclonedx-bom", "kind": "pypi", "pypi": "cyclonedx-bom", "repo": "CycloneDX/cyclonedx-python", "category": "security/supply-chain", "level": "L1/UNQUALIFIED-CANDIDATE"},
    {"engine": "ruff", "kind": "pypi", "pypi": "ruff", "repo": "astral-sh/ruff", "category": "L1_CLAIM_ONLY", "level": "L1/CLAIM-ONLY"},
    {"engine": "ripgrep", "kind": "gh_binary", "pypi": None, "repo": "BurntSushi/ripgrep", "category": "repository-intelligence", "level": "L1/UNQUALIFIED-CANDIDATE"},
    {"engine": "gitleaks", "kind": "gh_binary", "pypi": None, "repo": "gitleaks/gitleaks", "category": "security/supply-chain", "level": "L1/OPTIONAL-UNVERIFIED"},
]


def _fetch_json(url: str) -> bytes:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "sclass-block6-facts-capture/1.0", "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=25) as resp:
        return resp.read()


def _write_with_sha(path: pathlib.Path, data: bytes) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()
    path.with_suffix(path.suffix + ".sha256").write_text(f"{digest}  {path.name}\n", encoding="utf-8", newline="\n")
    return digest


def _extract_license(info: Dict[str, Any]) -> str:
    lic_expr = info.get("license_expression")
    if isinstance(lic_expr, str) and lic_expr.strip():
        return lic_expr.strip()
    lic = info.get("license")
    if isinstance(lic, str) and lic.strip() and len(lic.strip()) <= 64:
        return lic.strip()
    classifiers = [c for c in (info.get("classifiers") or []) if isinstance(c, str) and c.startswith("License ::")]
    if classifiers:
        return "CLASSIFIER_ONLY:" + "; ".join(classifiers)
    return "UNVERIFIED"


def capture_engine(spec: Dict[str, Any], captured_at: str) -> Dict[str, Any]:
    eng = spec["engine"]
    edir = FACTS_DIR / eng
    edir.mkdir(parents=True, exist_ok=True)
    LOCKS_DIR.mkdir(parents=True, exist_ok=True)

    summary: Dict[str, Any] = {
        "engine": eng,
        "kind": spec["kind"],
        "category": spec["category"],
        "level": spec["level"],
        "captured_at_utc": captured_at,
        "repo": spec["repo"],
        "pypi_package": spec["pypi"],
        "version": "UNVERIFIED",
        "license": "UNVERIFIED",
        "first_release_date": "UNVERIFIED",
        "latest_release_date": "UNVERIFIED",
        "lock_file": "UNVERIFIED",
        "lock_sha256": "UNVERIFIED",
        "raw_files": {},
        "reviewer_reference": "UNVERIFIED",
        "obligations_note": "UNVERIFIED (pending Ak review / TD-26)",
    }

    if spec["kind"] == "pypi":
        raw_pypi = _fetch_json(f"https://pypi.org/pypi/{spec['pypi']}/json")
        # Save compact deterministic facts extract instead of multi-MB full release history, plus raw sha256!
        pypi_obj = json.loads(raw_pypi.decode("utf-8"))
        info = pypi_obj.get("info") or {}
        ver = str(info.get("version") or "UNVERIFIED")
        releases = pypi_obj.get("releases") or {}
        all_dates: List[str] = []
        for files in releases.values():
            for f in files or []:
                ut = f.get("upload_time_iso_8601")
                if isinstance(ut, str) and ut:
                    all_dates.append(ut)
        all_dates.sort()
        cur_files = releases.get(ver) or []
        wheel_hashes = sorted(
            (str(f.get("filename")), str((f.get("digests") or {}).get("sha256") or ""))
            for f in cur_files
            if isinstance(f, dict) and (f.get("digests") or {}).get("sha256")
        )
        facts_payload = {
            "engine": eng,
            "source_url": f"https://pypi.org/pypi/{spec['pypi']}/json",
            "source_raw_sha256": hashlib.sha256(raw_pypi).hexdigest(),
            "captured_at_utc": captured_at,
            "version": ver,
            "license": _extract_license(info),
            "requires_python": info.get("requires_python") or "UNVERIFIED",
            "first_release_date": all_dates[0] if all_dates else "UNVERIFIED",
            "latest_release_date": all_dates[-1] if all_dates else "UNVERIFIED",
            "artifact_sha256s": dict(wheel_hashes),
            "reviewer_reference": "UNVERIFIED",
        }
        sha = _write_with_sha(
            edir / "facts.json",
            (json.dumps(facts_payload, sort_keys=True, indent=2) + "\n").encode("utf-8"),
        )
        summary["version"] = ver
        summary["license"] = facts_payload["license"]
        summary["first_release_date"] = facts_payload["first_release_date"]
        summary["latest_release_date"] = facts_payload["latest_release_date"]
        summary["raw_files"]["facts.json"] = sha

        if wheel_hashes:
            lock_lines = [
                f"# Hash-locked single-package pin for {eng} (captured {captured_at})",
                f"# License: {facts_payload['license']} | Category: {spec['category']}",
                f"# Transitive dependency audit status: UNVERIFIED (TD-26)",
                f"{spec['pypi']}=={ver} \\",
            ]
            for i, (_fname, hval) in enumerate(wheel_hashes):
                end = " \\" if i < len(wheel_hashes) - 1 else ""
                lock_lines.append(f"    --hash=sha256:{hval}{end}")
            lock_bytes = ("\n".join(lock_lines) + "\n").encode("utf-8")
            lock_path = LOCKS_DIR / f"{eng}.txt"
            lsha = _write_with_sha(lock_path, lock_bytes)
            summary["lock_file"] = lock_path.relative_to(REPO_ROOT).as_posix()
            summary["lock_sha256"] = lsha
    else:
        try:
            raw_rel = _fetch_json(f"https://api.github.com/repos/{spec['repo']}/releases/latest")
            rel_obj = json.loads(raw_rel.decode("utf-8"))
            tag = str(rel_obj.get("tag_name") or "UNVERIFIED")
            pub = str(rel_obj.get("published_at") or "UNVERIFIED")
            assets = [
                {"name": a.get("name"), "digest": a.get("digest") or "UNVERIFIED", "size": a.get("size")}
                for a in (rel_obj.get("assets") or [])
                if isinstance(a, dict)
            ]
            repo_raw = _fetch_json(f"https://api.github.com/repos/{spec['repo']}")
            repo_obj = json.loads(repo_raw.decode("utf-8"))
            lic_obj = repo_obj.get("license") or {}
            lic = str(lic_obj.get("spdx_id") or "UNVERIFIED")
            facts_payload = {
                "engine": eng,
                "source_url": f"https://api.github.com/repos/{spec['repo']}/releases/latest",
                "source_raw_sha256": hashlib.sha256(raw_rel).hexdigest(),
                "captured_at_utc": captured_at,
                "version": tag,
                "license": lic,
                "latest_release_date": pub,
                "created_at": repo_obj.get("created_at") or "UNVERIFIED",
                "assets": assets,
                "reviewer_reference": "UNVERIFIED",
            }
            sha = _write_with_sha(
                edir / "facts.json",
                (json.dumps(facts_payload, sort_keys=True, indent=2) + "\n").encode("utf-8"),
            )
            summary["version"] = tag
            summary["license"] = lic
            summary["first_release_date"] = facts_payload["created_at"]
            summary["latest_release_date"] = pub
            summary["raw_files"]["facts.json"] = sha
            # Write binary checksum manifest lockfile (honest UNVERIFIED if GitHub omits digest)
            lock_lines = [
                f"# Binary release checksum manifest for {eng} {tag} (captured {captured_at})",
                f"# License: {lic} | Category: {spec['category']}",
                f"# Note: binary release assets only (not pip-installable).",
            ]
            for a in assets:
                if isinstance(a["name"], str) and "linux" in a["name"].lower() and ("x86_64" in a["name"].lower() or "x64" in a["name"].lower()):
                    lock_lines.append(f"{a['name']}  {a['digest']}")
            lock_bytes = ("\n".join(lock_lines) + "\n").encode("utf-8")
            lock_path = LOCKS_DIR / f"{eng}.txt"
            lsha = _write_with_sha(lock_path, lock_bytes)
            summary["lock_file"] = lock_path.relative_to(REPO_ROOT).as_posix()
            summary["lock_sha256"] = lsha
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            facts_payload = {
                "engine": eng,
                "source_url": f"https://api.github.com/repos/{spec['repo']}/releases/latest",
                "captured_at_utc": captured_at,
                "status": "UNVERIFIED",
                "error": str(exc),
                "reviewer_reference": "UNVERIFIED",
            }
            sha = _write_with_sha(
                edir / "facts.json",
                (json.dumps(facts_payload, sort_keys=True, indent=2) + "\n").encode("utf-8"),
            )
            summary["raw_files"]["facts.json"] = sha

    return summary


def main() -> int:
    captured_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    summaries = []
    for spec in ENGINES:
        try:
            s = capture_engine(spec, captured_at)
        except Exception as exc:
            print(f"ERROR capturing {spec['engine']}: {exc}", file=sys.stderr)
            return 1
        summaries.append(s)
        print(f"CAPTURED {s['engine']:14s} ver={s['version']:12s} lic={s['license'][:30]:30s} lock_sha={s['lock_sha256'][:12]}")
    manifest_bytes = (json.dumps({"captured_at_utc": captured_at, "engines": summaries}, sort_keys=True, indent=2) + "\n").encode("utf-8")
    msha = _write_with_sha(FACTS_DIR / "manifest.json", manifest_bytes)
    print(f"MANIFEST sha256={msha} count={len(summaries)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
