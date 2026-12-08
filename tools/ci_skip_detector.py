#!/usr/bin/env python3
"""CI Log Skip-Detector & Boundary Execution Counter (WI-130).

Fetches completed GitHub Actions workflow runs/job logs via `gh api` for a commit
or PR head, parses M5 / M6 / Verification logs, and verifies:
- 0 skipped and 0 xfailed tests across M5 and Verification Linux jobs
- Executed M5 + adversarial Linux boundary test count >= local Linux count
"""
from __future__ import annotations

import json
import re
import subprocess
from typing import Any, Dict, List, Optional


def _parse_pytest_counts(log_text: str) -> Dict[str, int]:
    passed = 0
    skipped = 0
    failed = 0
    xfailed = 0
    for m in re.finditer(r"=+\s*(.*?)\s+in\s+[\d\.]+s(?:\s*\([\d:]+\))?\s*=+", log_text):
        seg = m.group(1)
        for key, var in (("passed", "passed"), ("skipped", "skipped"), ("failed", "failed"), ("xfailed", "xfailed")):
            km = re.search(rf"(\d+)\s+{key}", seg)
            if km:
                if var == "passed":
                    passed += int(km.group(1))
                elif var == "skipped":
                    skipped += int(km.group(1))
                elif var == "failed":
                    failed += int(km.group(1))
                elif var == "xfailed":
                    xfailed += int(km.group(1))
    return {"passed": passed, "skipped": skipped, "failed": failed, "xfailed": xfailed}


def inspect_ci_run_logs(
    head_sha: str,
    *,
    repo: str = "ak-bharadwaj/S-class",
    local_adversarial_count: int = 24,
) -> Dict[str, Any]:
    """Query completed workflow runs for `head_sha` and validate M5, M6, and Verification logs."""
    runs_raw = subprocess.run(
        ["gh", "api", f"repos/{repo}/actions/runs?head_sha={head_sha}"],
        capture_output=True,
        text=True,
        check=True,
    )
    runs = json.loads(runs_raw.stdout).get("workflow_runs", [])
    ci_runs = [r for r in runs if r.get("name") == "S-Class CI" and r.get("status") == "completed"]
    if not ci_runs:
        return {"checked": False, "reason": f"No completed S-Class CI runs for {head_sha}", "jobs": []}

    run_id = ci_runs[0]["id"]
    jobs_raw = subprocess.run(
        ["gh", "api", f"repos/{repo}/actions/runs/{run_id}/jobs"],
        capture_output=True,
        text=True,
        check=True,
    )
    jobs = json.loads(jobs_raw.stdout).get("jobs", [])
    report_jobs: List[Dict[str, Any]] = []
    m5_executed_total = 0
    all_zero_skips = True

    for job in jobs:
        jname = job.get("name", "")
        if not (
            jname.startswith("M5 ")
            or jname.startswith("M6 ")
            or jname.startswith("Verification ")
        ):
            continue
        log_proc = subprocess.run(
            ["gh", "api", f"repos/{repo}/actions/jobs/{job['id']}/logs"],
            capture_output=True,
            text=True,
        )
        log_text = log_proc.stdout if log_proc.returncode == 0 else ""
        counts = _parse_pytest_counts(log_text)
        m5_or_adv_hits = len(re.findall(r"(test_m5_|test_adversarial_linux_|test_unavailable_)", log_text))
        if jname.startswith("M5 "):
            m5_executed_total = max(m5_executed_total, counts["passed"], m5_or_adv_hits)
        if counts["skipped"] > 0 or counts["xfailed"] > 0:
            all_zero_skips = False
            job_verdict = "PARTIAL"
        elif job.get("conclusion") == "success":
            job_verdict = "PASS"
        else:
            job_verdict = "FAIL"
        report_jobs.append(
            {
                "name": jname,
                "conclusion": job.get("conclusion"),
                "verdict": job_verdict,
                "counts": counts,
                "boundary_hits": m5_or_adv_hits,
            }
        )

    m5_count_ok = True
    if any(j["name"].startswith("M5 ") for j in report_jobs):
        m5_count_ok = m5_executed_total >= local_adversarial_count

    if not all_zero_skips:
        overall_status = "PARTIAL"
    elif m5_count_ok and all(j["verdict"] == "PASS" for j in report_jobs):
        overall_status = "PASS"
    else:
        overall_status = "FAIL"

    return {
        "checked": True,
        "status": overall_status,
        "run_id": run_id,
        "head_sha": head_sha,
        "all_zero_skips": all_zero_skips,
        "m5_executed_total": m5_executed_total,
        "local_adversarial_count": local_adversarial_count,
        "m5_count_ok": m5_count_ok,
        "jobs": report_jobs,
    }


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("sha")
    ap.add_argument("--local-count", type=int, default=24)
    args = ap.parse_args()
    out = inspect_ci_run_logs(args.sha, local_adversarial_count=args.local_count)
    print(json.dumps(out, indent=2))
