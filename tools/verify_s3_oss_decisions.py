#!/usr/bin/env python3
"""N7: S3-Plane OSS Decision Record Generator & Verifier (R9-257..R9-267)."""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import shutil
import subprocess
import sys
import urllib.request
from datetime import datetime, timezone
from typing import Any, Dict, List, Mapping, Optional, Tuple

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from sclass.product.adapter_qualification_contract import DECLARED_ADAPTER_CATEGORIES  # noqa: E402

DECISIONS_PATH = REPO_ROOT / "product/oss-evidence/s3-decisions.json"
MEMO_PATH = REPO_ROOT / "docs/design-notes/S3-OSS-DECISION-MEMO.md"

ALLOWED_DECISIONS = frozenset({"ADOPT-PRIMARY", "ADOPT-FALLBACK", "CONTENT-ONLY", "DEFER", "REJECT"})
EXPECTED_IDS: Tuple[str, ...] = tuple(f"R9-{n}" for n in range(257, 268))
ALLOWED_F10_CATEGORIES = frozenset(DECLARED_ADAPTER_CATEGORIES) | {"none"}

S3_SPEC_ROWS: Tuple[Dict[str, Any], ...] = (
    {
        "id": "R9-257",
        "name": "LiteLLM",
        "github_repo": "BerriAI/litellm",
        "pypi_package": "litellm",
        "decision": "DEFER",
        "f10_category": "none",
        "block_relevance": "Not required by any Block 5 (Guidance/MCP/StepPack) or Block 6 requirement (S-Class defers multi-provider LLM router gateways).",
    },
    {
        "id": "R9-258",
        "name": "any-llm",
        "github_repo": "mozilla-ai/any-llm",
        "pypi_package": "any-llm-sdk",
        "decision": "DEFER",
        "f10_category": "none",
        "block_relevance": "Not required by any Block 5 or Block 6 requirement (provider-agnostic LLM SDK outside Block 5 scope).",
    },
    {
        "id": "R9-259",
        "name": "Instructor",
        "github_repo": "567-labs/instructor",
        "pypi_package": "instructor",
        "decision": "DEFER",
        "f10_category": "none",
        "block_relevance": "Not required by any Block 5 or Block 6 requirement (LLM structured-output wrapper unused by deterministic StepPack/Wire plane).",
    },
    {
        "id": "R9-260",
        "name": "Outlines",
        "github_repo": "dottxt-ai/outlines",
        "pypi_package": "outlines",
        "decision": "DEFER",
        "f10_category": "none",
        "block_relevance": "Not required by any Block 5 or Block 6 requirement (token-level constrained decoding outside Block 5 scope).",
    },
    {
        "id": "R9-261",
        "name": "BAML",
        "github_repo": "BoundaryML/baml",
        "pypi_package": "baml-py",
        "decision": "DEFER",
        "f10_category": "none",
        "block_relevance": "Not required by any Block 5 or Block 6 requirement (sub-1.0 version 0.226.3 DSL/runtime outside Block 5 scope).",
    },
    {
        "id": "R9-262",
        "name": "Pydantic AI",
        "github_repo": "pydantic/pydantic-ai",
        "pypi_package": "pydantic-ai",
        "decision": "DEFER",
        "f10_category": "none",
        "block_relevance": "Not required by any Block 5 or Block 6 requirement (external agent framework; S-Class owns kernel worker & wire contracts).",
    },
    {
        "id": "R9-263",
        "name": "A2A protocol",
        "github_repo": "a2aproject/A2A",
        "pypi_package": None,
        "decision": "DEFER",
        "f10_category": "none",
        "block_relevance": "Not required by any Block 5 or Block 6 requirement (inter-agent protocol outside WI-121 MCP v1 scope).",
    },
    {
        "id": "R9-264",
        "name": "AGENTS.md convention",
        "github_repo": "agentsmd/agents.md",
        "pypi_package": None,
        "decision": "CONTENT-ONLY",
        "f10_category": "none",
        "block_relevance": "Relevant to Block 5 guidance projection/skills conventions only as untrusted advisory content (PD-CH7-008); zero kernel/gate authority.",
    },
    {
        "id": "R9-265",
        "name": "Model Context Protocol",
        "github_repo": "modelcontextprotocol/python-sdk",
        "pypi_package": "mcp",
        "decision": "ADOPT-FALLBACK",
        "f10_category": "none",
        "block_relevance": (
            "Relevant to Block 5 WI-121 / T6: candidate mcp==2.3.0 has MIT licence, 0 unfixed HIGH/CRITICAL advisories affecting 2.3.0 "
            "(12 historical fixed advisories reviewed), hash-complete candidate lock at product/qualification/locks/mcp-sdk.lock; "
            "eligible to enter Block 3 factory as fallback while kernel-owned stdlib stdio JSON-RPC server remains primary recommendation; qualification_status=UNVERIFIED (no CI evidence)."
        ),
    },
    {
        "id": "R9-266",
        "name": "opencodex",
        "github_repo": None,
        "pypi_package": None,
        "decision": "DEFER",
        "f10_category": "none",
        "block_relevance": (
            "Upstream identity UNVERIFIED in repo ledger (GitHub search yields competing repositories with conflicting licences including MIT and AGPL-3.0); "
            "not required by any Block 5 or Block 6 requirement."
        ),
    },
    {
        "id": "R9-267",
        "name": "Plano",
        "github_repo": "katanemo/plano",
        "pypi_package": None,
        "decision": "DEFER",
        "f10_category": "none",
        "block_relevance": "Not required by any Block 5 or Block 6 requirement (prompt/model proxy gateway outside Block 5 scope).",
    },
)


def _get_gh_token() -> Optional[str]:
    tok = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if tok:
        return tok.strip()
    for candidate in ("gh", "/mnt/c/Program Files/GitHub CLI/gh.exe"):
        if candidate == "gh" and not shutil.which("gh"):
            continue
        if candidate.startswith("/") and not pathlib.Path(candidate).is_file():
            continue
        try:
            res = subprocess.check_output([candidate, "auth", "token"], text=True, stderr=subprocess.DEVNULL).strip()
            if res:
                return res
        except Exception:
            continue
    return None


def _fetch_json(url: str, *, gh_token: Optional[str] = None) -> Any:
    headers = {"User-Agent": "sclass-s3-oss-decisions/1.0"}
    if gh_token:
        headers["Accept"] = "application/vnd.github+json"
        headers["Authorization"] = f"Bearer {gh_token}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_s3_decisions_document() -> Dict[str, Any]:
    tok = _get_gh_token()
    retrieved_at = datetime.now(timezone.utc).isoformat()
    rows: List[Dict[str, Any]] = []

    for spec in S3_SPEC_ROWS:
        rid = spec["id"]
        repo = spec["github_repo"]
        pypi = spec["pypi_package"]
        live_facts: Dict[str, Any] = {}
        fact_parts: List[str] = []
        source_url = "UNVERIFIED"

        if repo:
            try:
                gh = _fetch_json(f"https://api.github.com/repos/{repo}", gh_token=tok)
                spdx = ((gh.get("license") or {}).get("spdx_id")) or "UNVERIFIED"
                archived = bool(gh.get("archived", False))
                pushed_at = str(gh.get("pushed_at") or "UNVERIFIED")
                html_url = str(gh.get("html_url") or f"https://github.com/{repo}")
                source_url = html_url
                live_facts.update({
                    "github_repo": repo,
                    "github_url": html_url,
                    "github_license_spdx": spdx,
                    "archived": archived,
                    "pushed_at": pushed_at,
                })
                fact_parts.append(f"GitHub {repo}: spdx={spdx}, archived={archived}, pushed_at={pushed_at[:10]}")
            except Exception:
                live_facts.update({"github_repo": repo, "github_fetch": "UNVERIFIED"})
                fact_parts.append(f"GitHub {repo}: UNVERIFIED")
        else:
            live_facts.update({"github_repo": "UNVERIFIED", "note": "No unambiguous upstream repo pinned in repo ledger"})
            fact_parts.append("upstream_repo=UNVERIFIED")

        if pypi:
            try:
                pdata = _fetch_json(f"https://pypi.org/pypi/{pypi}/json")
                info = pdata["info"]
                ver = str(info.get("version") or "UNVERIFIED")
                lic = str(info.get("license_expression") or info.get("license") or "UNVERIFIED").splitlines()[0][:64]
                if "MIT" in lic and "Permission is hereby granted" in lic:
                    lic = "MIT"
                live_facts.update({
                    "pypi_package": pypi,
                    "pypi_url": f"https://pypi.org/pypi/{pypi}/json",
                    "pypi_version": ver,
                    "pypi_license": lic,
                })
                if source_url == "UNVERIFIED":
                    source_url = f"https://pypi.org/pypi/{pypi}/json"
                fact_parts.append(f"PyPI {pypi}=={ver} (lic={lic})")
            except Exception:
                live_facts.update({"pypi_package": pypi, "pypi_fetch": "UNVERIFIED"})
                fact_parts.append(f"PyPI {pypi}: UNVERIFIED")

        reason = f"{'; '.join(fact_parts)}. {spec['block_relevance']}"
        qual_status = "UNVERIFIED" if spec["decision"].startswith("ADOPT-") else "NOT_APPLICABLE"
        rows.append({
            "id": rid,
            "name": spec["name"],
            "decision": spec["decision"],
            "f10_category": spec["f10_category"],
            "qualification_status": qual_status,
            "source_url": source_url,
            "retrieved_at": retrieved_at,
            "objective_reason": reason,
            "live_facts": live_facts,
        })

    return {
        "schema": "sclass/s3-oss-decisions/v1",
        "retrieved_at": retrieved_at,
        "count": len(rows),
        "qualified_count": 0,
        "rows": rows,
    }


def verify_s3_decisions_file(path: pathlib.Path = DECISIONS_PATH) -> Tuple[bool, Dict[str, Any]]:
    if not path.is_file():
        return False, {"error": f"Missing {path}"}
    raw = path.read_bytes()
    if b"\r\n" in raw:
        return False, {"error": f"CRLF line endings forbidden in {path}"}
    data = json.loads(raw.decode("utf-8"))
    rows = data.get("rows") or []
    errors: List[str] = []

    if len(rows) != 11:
        errors.append(f"Expected 11 rows, got {len(rows)}")
    seen_ids: List[str] = []
    for idx, row in enumerate(rows):
        if not isinstance(row, Mapping):
            errors.append(f"Row {idx} is not a mapping")
            continue
        rid = str(row.get("id") or "")
        seen_ids.append(rid)
        dec = str(row.get("decision") or "")
        if dec not in ALLOWED_DECISIONS:
            errors.append(f"{rid}: invalid decision {dec!r}")
        f10 = str(row.get("f10_category") or "")
        if f10 not in ALLOWED_F10_CATEGORIES:
            errors.append(f"{rid}: invalid f10_category {f10!r}")
        if str(row.get("qualification_status") or "").upper() == "QUALIFIED":
            errors.append(f"{rid}: QUALIFIED forbidden without CI/reviewer evidence")
        reason = str(row.get("objective_reason") or "").strip()
        if not reason:
            errors.append(f"{rid}: empty objective_reason")
        surl = str(row.get("source_url") or "").strip()
        if surl != "UNVERIFIED" and not (surl.startswith("https://") or surl.startswith("http://")):
            errors.append(f"{rid}: invalid source_url {surl!r}")
        rat = str(row.get("retrieved_at") or "").strip()
        if rat != "UNVERIFIED":
            try:
                datetime.fromisoformat(rat)
            except ValueError:
                errors.append(f"{rid}: invalid retrieved_at {rat!r}")

    if len(seen_ids) != len(set(seen_ids)):
        errors.append(f"Duplicate IDs detected: {seen_ids}")
    if set(seen_ids) != set(EXPECTED_IDS):
        errors.append(f"ID set mismatch: expected {EXPECTED_IDS}, got {seen_ids}")

    ok = len(errors) == 0
    return ok, {
        "status": "PASS" if ok else "FAIL",
        "count": len(rows),
        "ids": seen_ids,
        "qualified_count": 0,
        "errors": errors,
        "rows": rows,
    }


def format_markdown_table(rows: List[Mapping[str, Any]]) -> str:
    lines = [
        "| ID | Tool / Spec | Decision | F10 Category | Qual Status | Source URL | Retrieved At | Objective Reason |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append(
            f"| {r['id']} | {r['name']} | {r['decision']} | {r['f10_category']} | "
            f"{r['qualification_status']} | {r['source_url']} | {r['retrieved_at']} | {r['objective_reason']} |"
        )
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description="Fetch/verify 11-row S3 OSS decision records (R9-257..R9-267).")
    ap.add_argument("--fetch", action="store_true", help="Fetch live GitHub/PyPI facts and write s3-decisions.json.")
    ap.add_argument("--print-table", action="store_true", help="Print 11-row Markdown table from JSON.")
    args = ap.parse_args()

    if args.fetch:
        doc = fetch_s3_decisions_document()
        DECISIONS_PATH.parent.mkdir(parents=True, exist_ok=True)
        DECISIONS_PATH.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8", newline="\n")

    ok, summary = verify_s3_decisions_file(DECISIONS_PATH)
    print(f"S3_OSS_DECISIONS: {summary.get('status', 'FAIL')} | rows={summary.get('count', 0)} | qualified_count={summary.get('qualified_count', 0)}")
    if summary.get("errors"):
        for err in summary["errors"]:
            print(f"ERROR: {err}")
    if ok and args.print_table:
        print()
        print(format_markdown_table(summary["rows"]))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
