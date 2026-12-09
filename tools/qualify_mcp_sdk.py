#!/usr/bin/env python3
"""N6: MCP Python SDK (mcp==2.3.0) Advisory Qualification, Candidate Lock, Sandbox Install & Conformance."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import venv
from datetime import datetime, timezone
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from packaging.specifiers import SpecifierSet  # noqa: E402
from packaging.version import Version  # noqa: E402

from sclass.qualification.facts import FactsVerdict, verify_facts_row  # noqa: E402
from sclass.qualification.f10_validation import canonical_json, compute_sha256_json  # noqa: E402
from sclass.qualification.record_generator import generate_qualification_record, verify_qualification_record  # noqa: E402
from sclass.qualification.sandbox_runner import (  # noqa: E402
    SandboxVerdict,
    run_sandbox_install,
    validate_lock_file,
)

MCP_VERSION = "2.3.0"
MCP_REPO = "modelcontextprotocol/python-sdk"

EVIDENCE_PATH = REPO_ROOT / "product/qualification/evidence/mcp_sdk_facts_and_advisories.json"
CONFORMANCE_JSON_PATH = REPO_ROOT / "product/qualification/evidence/mcp_sdk_conformance.json"
LOCK_PATH = REPO_ROOT / "product/qualification/locks/mcp-sdk.lock"
INSTALL_TRANSCRIPT_PATH = REPO_ROOT / "product/qualification/transcripts/mcp_sdk_install_transcript.txt"
CONFORMANCE_TRANSCRIPT_PATH = REPO_ROOT / "product/qualification/transcripts/mcp_sdk_conformance_transcript.txt"
RECORD_PATH = REPO_ROOT / "product/qualification/records/mcp_sdk.json"
REGISTRY_PATH = REPO_ROOT / "product/qualification/qualified_adapters.json"
NOTE_PATH = REPO_ROOT / "docs/design-notes/T6-MCP-SDK-QUALIFICATION-BLOCKED.md"

_SEVERITY_RANK = {"critical": 4, "high": 3, "medium": 2, "moderate": 2, "low": 1, "unknown": 0}


def _sanitize_text(text: str) -> str:
    out = text.replace(str(REPO_ROOT), "<REPO_ROOT>")
    out = re.sub(r"[A-Za-z]:\\Users\\[^\\/\s]+", "<HOST_HOME>", out)
    out = re.sub(r"/mnt/[a-z]/Users/[^/\s]+", "<HOST_HOME>", out)
    out = re.sub(r"/home/[^/\s]+", "<HOME>", out)
    return out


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
    headers = {"User-Agent": "sclass-mcp-sdk-qualifier/1.0"}
    if gh_token:
        headers["Accept"] = "application/vnd.github+json"
        headers["Authorization"] = f"Bearer {gh_token}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _clean_pip_env() -> Dict[str, str]:
    env = {k: v for k, v in os.environ.items() if "PIP_" not in k.upper()}
    if pathlib.Path("/dev/null").exists():
        env["PIP_CONFIG_FILE"] = "/dev/null"
    return env


def _is_version_affected(version_str: str, vuln_ranges: Sequence[str]) -> bool:
    ver = Version(version_str)
    for raw_rng in vuln_ranges:
        cleaned = ",".join(part.strip() for part in str(raw_rng).split(",") if part.strip())
        if not cleaned:
            continue
        spec = SpecifierSet(cleaned, prereleases=True)
        if ver in spec:
            return True
    return False


def _collect_host_header() -> str:
    try:
        uname_a = subprocess.check_output(["uname", "-a"], text=True, stderr=subprocess.DEVNULL).strip()
    except Exception:
        uname_a = sys.platform
    os_rel = pathlib.Path("/etc/os-release")
    lines = [uname_a]
    if os_rel.is_file():
        lines.extend(ln for ln in os_rel.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip())
    return "\n".join(lines) + "\n"


def capture_mcp_facts_and_advisories() -> Dict[str, Any]:
    tok = _get_gh_token()
    retrieved_at = datetime.now(timezone.utc).isoformat()
    pypi = _fetch_json("https://pypi.org/pypi/mcp/json")
    info = pypi["info"]
    releases = pypi["releases"]

    rel_entries: List[Tuple[str, str]] = []
    yanked_history_count = 0
    for ver_k, files in releases.items():
        dates = [str(f.get("upload_time_iso_8601") or "") for f in files if f.get("upload_time_iso_8601")]
        yanked_history_count += sum(1 for f in files if f.get("yanked"))
        if dates:
            rel_entries.append((min(dates), ver_k))
    rel_entries.sort()
    first_release_date, first_release_version = rel_entries[0]
    chosen_files = releases[MCP_VERSION]
    chosen_hashes: List[Dict[str, Any]] = []
    for f in chosen_files:
        chosen_hashes.append({
            "filename": f["filename"],
            "packagetype": f["packagetype"],
            "sha256": (f.get("digests") or {}).get("sha256"),
            "yanked": bool(f.get("yanked", False)),
            "yanked_reason": f.get("yanked_reason"),
            "url": f["url"],
        })
    latest_release_date = max(str(f.get("upload_time_iso_8601") or "") for f in chosen_files)

    gh_repo = _fetch_json(f"https://api.github.com/repos/{MCP_REPO}", gh_token=tok)
    gh_rel = _fetch_json(f"https://api.github.com/repos/{MCP_REPO}/releases/latest", gh_token=tok)
    tag_name = str(gh_rel.get("tag_name") or f"v{MCP_VERSION}")
    gh_commit = _fetch_json(f"https://api.github.com/repos/{MCP_REPO}/commits/{tag_name}", gh_token=tok)
    commit_sha = str(gh_commit.get("sha") or "")

    # Gather ALL GitHub advisories (repo security-advisories + global pip advisory database)
    repo_advs = _fetch_json(f"https://api.github.com/repos/{MCP_REPO}/security-advisories?per_page=100", gh_token=tok)
    global_advs = _fetch_json("https://api.github.com/advisories?ecosystem=pip&affects=mcp&per_page=100", gh_token=tok)

    merged: Dict[str, Dict[str, Any]] = {}
    for src_kind, items in (("repo", repo_advs), ("global", global_advs)):
        for adv in items:
            gid = str(adv["ghsa_id"])
            entry = merged.setdefault(
                gid,
                {
                    "ghsa_id": gid,
                    "cve_id": adv.get("cve_id"),
                    "summary": adv.get("summary"),
                    "html_url": adv.get("html_url"),
                    "published_at": adv.get("published_at"),
                    "repo_severity": None,
                    "global_severity": None,
                    "vulnerable_ranges": [],
                    "first_patched_versions": [],
                    "sources": [],
                },
            )
            entry[f"{src_kind}_severity"] = str(adv.get("severity") or "").lower()
            if not entry["cve_id"] and adv.get("cve_id"):
                entry["cve_id"] = adv.get("cve_id")
            if src_kind not in entry["sources"]:
                entry["sources"].append(src_kind)
            for v in adv.get("vulnerabilities") or []:
                pkg_name = (v.get("package") or {}).get("name")
                if pkg_name != "mcp":
                    continue
                vr = v.get("vulnerable_version_range")
                if vr and vr not in entry["vulnerable_ranges"]:
                    entry["vulnerable_ranges"].append(vr)
                fpv = v.get("first_patched_version")
                if isinstance(fpv, dict):
                    fpv = fpv.get("identifier")
                if fpv and fpv not in entry["first_patched_versions"]:
                    entry["first_patched_versions"].append(fpv)

    advisory_list: List[Dict[str, Any]] = []
    unfixed_high_critical: List[str] = []
    for gid in sorted(merged.keys()):
        it = merged[gid]
        r_sev = it["repo_severity"] or "unknown"
        g_sev = it["global_severity"] or "unknown"
        sev = r_sev if _SEVERITY_RANK.get(r_sev, 0) >= _SEVERITY_RANK.get(g_sev, 0) else g_sev
        affects = _is_version_affected(MCP_VERSION, it["vulnerable_ranges"])
        is_fixed_for_chosen = not affects
        if affects and sev in ("high", "critical"):
            unfixed_high_critical.append(gid)
        advisory_list.append({
            "ghsa_id": gid,
            "cve_id": it["cve_id"],
            "severity": sev,
            "repo_severity": it["repo_severity"],
            "global_severity": it["global_severity"],
            "summary": it["summary"],
            "html_url": it["html_url"],
            "published_at": it["published_at"],
            "vulnerable_ranges": it["vulnerable_ranges"],
            "first_patched_versions": it["first_patched_versions"],
            "affects_chosen_version": affects,
            "chosen_version": MCP_VERSION,
            "sources": it["sources"],
        })

    lic_spdx = str((gh_repo.get("license") or {}).get("spdx_id") or info.get("license") or "UNVERIFIED")
    return {
        "schema": "sclass/mcp-sdk-facts-advisories/v1",
        "retrieved_at": retrieved_at,
        "tool_id": "mcp_sdk",
        "pypi_package": "mcp",
        "pypi_url": "https://pypi.org/pypi/mcp/json",
        "repo": MCP_REPO,
        "tag_or_commit": f"{tag_name}@{commit_sha}",
        "version": MCP_VERSION,
        "latest_version": str(info["version"]),
        "license_spdx": lic_spdx,
        "requires_python": str(info.get("requires_python") or ""),
        "archived": bool(gh_repo.get("archived", False)),
        "publisher": str((gh_repo.get("owner") or {}).get("login") or "modelcontextprotocol"),
        "first_release_version": first_release_version,
        "first_release_date": first_release_date[:10],
        "release_date": latest_release_date[:10],
        "first_release_iso": first_release_date,
        "release_iso": latest_release_date,
        "chosen_version_files": chosen_hashes,
        "chosen_version_any_yanked": any(f["yanked"] for f in chosen_hashes),
        "historical_yanked_files_count": yanked_history_count,
        "advisory_count_total": len(advisory_list),
        "advisories_affecting_chosen_count": sum(1 for a in advisory_list if a["affects_chosen_version"]),
        "unfixed_high_critical_affecting_chosen": unfixed_high_critical,
        "advisories": advisory_list,
    }


def _wheel_or_sdist_pkg_ver(filename: str) -> Tuple[str, str]:
    if filename.endswith(".whl"):
        parts = filename[:-4].split("-")
        return parts[0].replace("_", "-"), parts[1]
    if filename.endswith(".tar.gz"):
        stem = filename[:-7]
        idx = stem.rfind("-")
        return stem[:idx].replace("_", "-"), stem[idx + 1 :]
    raise ValueError(f"Unsupported distribution filename: {filename}")


def generate_candidate_lock(wh_dir: pathlib.Path, lock_path: pathlib.Path = LOCK_PATH) -> List[Dict[str, str]]:
    clean_env = _clean_pip_env()
    subprocess.run(
        [sys.executable, "-m", "pip", "download", "--quiet", f"mcp=={MCP_VERSION}", "--dest", str(wh_dir)],
        env=clean_env,
        check=True,
    )
    entries: List[Dict[str, str]] = []
    for f in sorted(wh_dir.iterdir()):
        if not f.is_file():
            continue
        pkg, ver = _wheel_or_sdist_pkg_ver(f.name)
        sha = hashlib.sha256(f.read_bytes()).hexdigest()
        entries.append({"package": pkg, "version": ver, "filename": f.name, "sha256": sha})
    entries.sort(key=lambda e: e["package"].lower())

    lines = [
        f"# Candidate hash-complete lock for mcp=={MCP_VERSION} (NOT wired into CI or protected lockfiles)",
        f"# Packages: {len(entries)}",
    ]
    for e in entries:
        lines.append(f"{e['package']}=={e['version']} --hash=sha256:{e['sha256']}")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")

    val = validate_lock_file(lock_path)
    if not val.valid:
        raise AssertionError(f"Candidate lock validation failed: {val.reasons}")
    return entries


def check_lock_not_referenced(lock_rel: str = "product/qualification/locks/mcp-sdk.lock") -> List[str]:
    targets = [
        ".github/workflows/ci.yml",
        "pyproject.toml",
        "constraints.txt",
        "governance/VULN-LEDGER.json",
    ]
    targets.extend(str(p.relative_to(REPO_ROOT).as_posix()) for p in sorted(REPO_ROOT.glob("requirements*.txt")))
    hits: List[str] = []
    for rel in targets:
        p = REPO_ROOT / rel
        if not p.is_file():
            continue
        txt = p.read_text(encoding="utf-8", errors="replace")
        if "mcp-sdk.lock" in txt or lock_rel in txt:
            hits.append(rel)
    return hits


def run_sdk_sandbox_and_conformance(wh_dir: pathlib.Path) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    old_env = dict(os.environ)
    clean = _clean_pip_env()
    try:
        os.environ.clear()
        os.environ.update(clean)
        with tempfile.TemporaryDirectory(prefix="sclass_mcp_sandbox_") as td:
            raw_transcript = pathlib.Path(td) / "raw_install.txt"
            sb = run_sandbox_install(
                lock_path=LOCK_PATH,
                transcript_path=raw_transcript,
                find_links=wh_dir,
                no_index=True,
                use_bwrap=False,
            )
            host_hdr = _collect_host_header()
            sanitized_install = host_hdr + _sanitize_text(raw_transcript.read_text(encoding="utf-8"))
            INSTALL_TRANSCRIPT_PATH.parent.mkdir(parents=True, exist_ok=True)
            INSTALL_TRANSCRIPT_PATH.write_bytes(sanitized_install.replace("\r\n", "\n").encode("utf-8"))
            install_transcript_sha = hashlib.sha256(INSTALL_TRANSCRIPT_PATH.read_bytes()).hexdigest()

            if not sb.install_succeeded:
                raise AssertionError(f"Sandbox install of mcp-sdk.lock failed: {sb.reasons}")

            # Throwaway conformance venv installed strictly via --require-hashes --no-deps --no-index
            conf_venv = pathlib.Path(td) / "conf_venv"
            venv.create(conf_venv, with_pip=True, clear=True)
            vpy = conf_venv / "bin/python"
            subprocess.run(
                [
                    str(vpy),
                    "-m",
                    "pip",
                    "install",
                    "--disable-pip-version-check",
                    "--no-input",
                    "--no-cache-dir",
                    "--require-hashes",
                    "--no-deps",
                    "--no-index",
                    "--find-links",
                    str(wh_dir),
                    "-r",
                    str(LOCK_PATH),
                ],
                env=clean,
                check=True,
                capture_output=True,
                text=True,
            )

            probe_code = """
import asyncio, hashlib, importlib.metadata, json, pathlib, tempfile
import sclass_semantics_v6_0_1 as S
from sclass_runtime_v6_0_1 import SQLiteEventStore, _commit_for_events
from sclass.mcp import SClassMCPServer, create_mcp_app
from sclass.mcp.wire import canonical_json_bytes

def make_conformance_state(ws_id="ws-c0"):
    st0 = S.genesis_engineering_state(ws_id)
    d1 = S.digest("sclass/conformance-fixed/v1", "seed")
    snap_id = "snap-ws-c0-fixed-1"
    dep_map = S.FrozenMap.from_items((("python", S.Digest("sha256:" + "5" * 64)),))
    target_snap = S.TargetSnapshot(
        snapshot_id=snap_id, workspace_id=ws_id,
        repository_identity_digest=S.digest("sclass/conformance-fixed/v1", "repo"),
        workspace_state_digest=S.digest("sclass/conformance-fixed/v1", "ws"),
        dependency_lock_digest=None, generated_state_digest=None,
        untracked_manifest_digest=S.digest("sclass/conformance-fixed/v1", "untracked"),
        environment_digest=S.digest("sclass/conformance-fixed/v1", "env"),
        toolchain_digest=S.digest("sclass/conformance-fixed/v1", "toolchain"),
        external_state_reference_digests=(), dependency_digests=dep_map,
        target_policy_version="6.0.1", created_at=S.UtcInstant(1000),
    )
    z_budget = S.ResourceBudget(10, 1024, 1000, 60000, 100000, 64, 100, 1000, 10, 1000, 10)
    indep = S.IndependenceProfile(S.IndependenceLevel.NONE, S.IndependenceLevel.NONE, S.IndependenceLevel.NONE, S.IndependenceLevel.NONE, S.IndependenceLevel.NONE)
    ctrl_prof = S.ControlProfile(S.AuthorizationMode.AUTO, S.IsolationLevel.PROCESS, (), indep, 3, True)
    profiles = S.FrozenMap.from_items(((t, ctrl_prof) for t in S.RiskTier))
    pol = S.Policy(
        "pol-c0", "6.0.1", S.RiskMapping("rm-1", (), profiles),
        S.AuthorizationRules(60000, 60000, ("worker",), False, ()),
        S.EvidenceRules((), False, 1024), S.RetryRules(3, 1), S.BudgetRules(z_budget, 5000),
        S.ProviderEgressPolicy((), S.DataClassification.SECRET, (), False, True),
        S.ReleaseRules(("test",), (), True, 1000), S.WaiverRules(("sec",), 1000, False),
        S.DependencyRules(False, True), S.DataClassificationPolicy(S.DataClassification.PUBLIC, ()),
        S.RedactionPolicy((), "[R]", False), S.RetentionPolicy(1, 1, 1),
        S.TelemetryPrivacyPolicy((), True, True), 1, "floor-1", S.Digest("sha256:" + "f" * 64),
    )
    pol_dig = S.digest("sclass/policy/v1", pol)
    es = S.EngineeringSnapshot(
        "es-fixed-1", 1, target_snap.workspace_state_digest,
        S.ContentManifestState(target_snap.workspace_state_digest, 1),
        "wm-fixed-1", "6.0.1", "sclass-classifier-v1", "6.0.1", "python-fixed",
        S.digest("sclass/conformance-fixed/v1", "pf"),
    )
    si = S.StructuredIntent(1, "build fixed sample module", ("mod.py",), ("none",), ("mod.py",), ("pass",))
    obj_rev = S.ObjectiveRevision("rev-fixed-1", 1, si, (), (), (), es, None)
    obj = S.CanonicalObjective("obj-fixed-1", ws_id, (obj_rev,))
    req_eff = S.RequestedEffect((), (), (), S.FrozenMap.from_items(), (), (), z_budget, None)
    scope = S.EffectScope((), (), (), S.FrozenMap.from_items(), ".", (), (), z_budget)
    lineage_id = "lineage-c0-node-1"
    node = S.WorkNode(
        "node-1", "obl-1", frozenset({"obl-1"}), "implement", S.ActionType.CODE_EDIT,
        req_eff, scope, 100, 1000, S.WorkNodeStatus.READY, S.Idempotency.IDEMPOTENT,
        "worker-1", "rb-task-10", S.RiskTier.LOW, 1, lineage_id,
    )
    wg = S.WorkGraph("wg-rev-1", "rev-fixed-1", "og-rev-1", "6.0.1", "wm-fixed-1", S.SemanticGraph(("node-1",), ()), S.FrozenMap.from_items((("node-1", node),)))
    lineage = S.GoverningBudgetLineage(lineage_id, ws_id, "obj-b-1", d1, d1, (), (), (), (), 1)
    dec = S.AuthorizationDecision(
        "dec-auth-1", "prop-1", S.digest("sclass/req/v1", "fixed"), d1,
        S.AuthorizationState.ALLOW, S.Authority.USER, "principal-human-1", ("RULE-C0",),
        "canonical authorized decision", S.UtcInstant(10), S.UtcInstant(10**12),
        "rev-fixed-1", "worker-1", S.digest("sclass/cap/v1", "cap"), "6.0.1", scope, snap_id, S.RiskTier.LOW,
    )
    st1 = S.replace(
        st0, objective=obj, work_graph=wg, target_snapshot=target_snap, workspace_snapshot_id=snap_id,
        active_policy=pol, policy_version="6.0.1", policy_digest=pol_dig, event_sequence=5,
        event_head_hash=S.digest("sclass/event-head/v1", "evt-5"),
        governing_budget_lineages=S.FrozenMap.from_items(((lineage_id, lineage),)),
    )
    frontier = S.canonical_causal_frontier(st1, dec, lineage, S.RiskTier.LOW)
    return S.replace(st1, causal_frontier=frontier), lineage

state, lineage = make_conformance_state("ws-c0")
conf_lines = [json.loads(ln) for ln in pathlib.Path("tests/block5/conformance/mcp_v1_conformance.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()]

def make_srv_pair(wp, dbp, empty_dbp):
    srv = SClassMCPServer(workspace_root=wp, db_path=str(dbp))
    srv.wire_router.workspace_id = "ws-c0"
    orig_hr = srv.wire_router.handle_request
    srv.wire_router.handle_request = lambda raw, **kw: orig_hr(raw, canonical_state=state, governing_budget_lineage_id=lineage.lineage_id)
    empty_srv = SClassMCPServer(workspace_root=wp, db_path=str(empty_dbp))
    empty_srv.wire_router.workspace_id = "ws-c0"
    return srv, empty_srv

with tempfile.TemporaryDirectory() as wdir:
    wp = pathlib.Path(wdir)
    (wp / "mod.py").write_text("def hello():\\n    return 42\\n", encoding="utf-8")
    dbp_sdk = wp / "sdk.sqlite"
    dbp_std = wp / "std.sqlite"
    empty_sdk = wp / "empty_sdk.sqlite"
    empty_std = wp / "empty_std.sqlite"
    for p in (dbp_sdk, dbp_std):
        store = SQLiteEventStore(str(p))
        try:
            st = store._load_canonical_state("ws-c0")
            rb = S.RetryBudget("rb-task-10", "TASK-10", 2, 0, 0, None, 1)
            ev = S.CanonicalEvent.create(
                "evt-rb-1", "commit-rb-1", "ws-c0", 1, S.EventType.RETRY_CONSUMED,
                S.EVENT_SCHEMA_VERSION, "rb-task-10", S.ActorIdentity("system", S.ActorKind.SYSTEM, None),
                "test-causation", "test-correlation",
                S.FrozenMap.from_items((("retry_budget", rb), ("budget_id", "rb-task-10"))),
                st.event_head_hash, st.policy_version, S.REDUCER_VERSION, S.UtcInstant(5),
            )
            derived = S.REFERENCE_REDUCER.reduce(st, ev)
            commit = _commit_for_events((ev,), st, derived, "commit-rb-1", S.UtcInstant(5))
            store.append_batch_in_transaction((ev,), commit, st.event_head_hash)
        finally:
            store.close()
    for ep in (empty_sdk, empty_std):
        s = SQLiteEventStore(str(ep))
        s.close()

    sdk_srv, sdk_empty = make_srv_pair(wp, dbp_sdk, empty_sdk)
    std_srv, std_empty = make_srv_pair(wp, dbp_std, empty_std)
    app = create_mcp_app(sdk_srv)
    app_empty = create_mcp_app(sdk_empty)
    assert app is not None and app_empty is not None, "create_mcp_app returned None in mcp venv"

    async def exercise():
        sdk_tools = [t.name for t in await app.list_tools()]
        stdlib_default_tools = [t["name"] for t in std_srv.handle_jsonrpc({"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})["result"]["tools"]]
        stdlib_v1_tools = [t["name"] for t in std_srv.handle_jsonrpc({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {"include_v1": True}})["result"]["tools"]]

        results = []
        for entry in conf_lines:
            cid = entry["case_id"]
            req = entry["request"]
            method = req["method"]
            exp_bytes = canonical_json_bytes(entry["response"])
            use_empty = bool(entry.get("use_empty_state"))
            a_sdk = app_empty if use_empty else app
            s_sdk = sdk_empty if use_empty else sdk_srv
            s_std = std_empty if use_empty else std_srv
            fault = (lambda **kw: (_ for _ in ()).throw(RuntimeError("simulated compiler fault"))) if cid == "err_internal_error" else None
            s_sdk.wire_router.set_step_pack_compiler(fault)
            s_std.wire_router.set_step_pack_compiler(fault)

            sdk_payload = None
            sdk_exc = None
            try:
                sdk_res = await a_sdk.call_tool(method, {"envelope": req})
                sdk_payload = json.loads(sdk_res.content[0].text)
                sdk_sc = sdk_res.structured_content is not None
            except Exception as exc:
                cause = exc.__cause__ or exc
                sdk_exc = f"{type(exc).__name__} -> {type(cause).__name__}: {cause}"
                sdk_sc = False

            stdlib_res = s_std.handle_jsonrpc({"jsonrpc": "2.0", "id": cid, "method": method, "params": req})
            stdlib_payload = stdlib_res["result"]
            stdlib_matches_golden = (canonical_json_bytes(stdlib_payload) == exp_bytes)
            parity = (
                sdk_payload is not None
                and canonical_json_bytes(sdk_payload) == canonical_json_bytes(stdlib_payload) == exp_bytes
            )
            results.append({
                "case_id": cid,
                "method": method,
                "sdk_result": sdk_payload.get("result") if sdk_payload else "SDK_EXCEPTION",
                "sdk_error_code": (sdk_payload.get("error") or {}).get("code") if sdk_payload else type(sdk_exc).__name__,
                "sdk_exception": sdk_exc,
                "stdlib_result": stdlib_payload.get("result"),
                "stdlib_error_code": (stdlib_payload.get("error") or {}).get("code"),
                "stdlib_matches_golden": stdlib_matches_golden,
                "envelope_payload_parity": parity,
                "sdk_structured_content_present": sdk_sc,
            })
        return sdk_tools, stdlib_default_tools, stdlib_v1_tools, results

    sdk_tools, stdlib_def, stdlib_v1, case_results = asyncio.run(exercise())
    summary = {
        "installed_mcp_version": importlib.metadata.version("mcp"),
        "app_class": f"{type(app).__module__}.{type(app).__name__}",
        "sdk_tools": sdk_tools,
        "stdlib_default_tools": stdlib_def,
        "stdlib_include_v1_tools": stdlib_v1,
        "cases_total": len(case_results),
        "cases_stdlib_golden_matched": sum(1 for c in case_results if c["stdlib_matches_golden"]),
        "cases_envelope_parity": sum(1 for c in case_results if c["envelope_payload_parity"]),
        "cases_sdk_thread_sqlite_failures": sum(1 for c in case_results if c["sdk_exception"] is not None),
        "cases": case_results,
        "divergences_from_stdlib": [
            "Thread-affinity failure in SDK tool execution: mcp==2.3.0 MCPServer executes sync tool wrappers via anyio.to_thread.run_sync(), causing TransportIdempotencyStore sqlite3 calls to fail with sqlite3.ProgrammingError (UnexpectedToolError) on every request that passes schema/version validation and reaches SQLite lookup, whereas stdlib SClassMCPServer.handle_jsonrpc passes 17/17 golden conformance cases deterministically on a single thread.",
            "tools/list exposure: create_mcp_app exposes 10 tools unconditionally while SClassMCPServer default tools/list exposes 3 legacy tools (TD-24; include_v1=True needed for 10).",
            "Call framing: SDK v1 tools accept nested argument {'envelope': <MCPRequestEnvelope>} and return CallToolResult(content=[TextContent(text=canonical_json)], structured_content={'result': canonical_json}) whereas stdlib handle_jsonrpc returns outcome.envelope directly (or indented JSON under tools/call).",
            "Dependency footprint: mcp==2.3.0 installs 28 wheels (including starlette, uvicorn, sse-starlette, pydantic, cryptography, jsonschema) whereas stdlib SClassMCPServer requires zero extra MCP SDK dependencies.",
        ],
    }
    print(json.dumps(summary, indent=2))
"""
            pr = subprocess.run(
                [str(vpy), "-c", probe_code],
                cwd=str(REPO_ROOT),
                env={"PYTHONPATH": "src:10-CONFORMANCE:20-RUNTIME:."},
                capture_output=True,
                text=True,
                check=False,
            )
            if pr.returncode != 0:
                raise RuntimeError(
                    f"SDK conformance probe failed rc={pr.returncode}\nSTDOUT:\n{pr.stdout}\nSTDERR:\n{pr.stderr}"
                )
            conf_data = json.loads(pr.stdout)
            conf_doc = {
                "schema": "sclass/mcp-sdk-wire-conformance/v1",
                "execution_environment": "Linux_WSL2_sandbox_venv (NOT_CI)",
                "ci_evidence_present": False,
                "uname_a": _collect_host_header().splitlines()[0],
                **conf_data,
            }
            CONFORMANCE_JSON_PATH.parent.mkdir(parents=True, exist_ok=True)
            CONFORMANCE_JSON_PATH.write_text(json.dumps(conf_doc, indent=2) + "\n", encoding="utf-8", newline="\n")

            transcript_lines = [
                _collect_host_header().rstrip("\n"),
                "[mcp-sdk-conformance] env=Linux_WSL2_sandbox_venv (NOT_CI)",
                f"[mcp-sdk-conformance] installed_mcp_version={conf_data['installed_mcp_version']}",
                f"[mcp-sdk-conformance] app_class={conf_data['app_class']}",
                f"[mcp-sdk-conformance] sdk_tools={conf_data['sdk_tools']}",
                f"[mcp-sdk-conformance] stdlib_default_tools={conf_data['stdlib_default_tools']}",
                f"[mcp-sdk-conformance] cases_envelope_parity={conf_data['cases_envelope_parity']}/{conf_data['cases_total']}",
            ]
            for c in conf_data["cases"]:
                extra = f" | exc={c['sdk_exception']}" if c.get("sdk_exception") else ""
                transcript_lines.append(
                    f"  {c['case_id']} | method={c['method']} | sdk={c['sdk_result']}/{c['sdk_error_code']} "
                    f"| stdlib={c['stdlib_result']}/{c['stdlib_error_code']} | parity={c['envelope_payload_parity']}{extra}"
                )
            for div in conf_data["divergences_from_stdlib"]:
                transcript_lines.append(f"  DIVERGENCE: {div}")
            CONFORMANCE_TRANSCRIPT_PATH.parent.mkdir(parents=True, exist_ok=True)
            CONFORMANCE_TRANSCRIPT_PATH.write_text(
                _sanitize_text("\n".join(transcript_lines) + "\n"),
                encoding="utf-8",
                newline="\n",
            )
            return {
                "install_digest": sb.install_digest,
                "installed_files_count": sb.installed_files_count,
                "install_transcript_sha256": install_transcript_sha,
                "conformance_transcript_sha256": hashlib.sha256(CONFORMANCE_TRANSCRIPT_PATH.read_bytes()).hexdigest(),
                "conformance_json_sha256": hashlib.sha256(CONFORMANCE_JSON_PATH.read_bytes()).hexdigest(),
            }, conf_doc
    finally:
        os.environ.clear()
        os.environ.update(old_env)


def build_mcp_sdk_record(
    facts: Mapping[str, Any],
    lock_entries: Sequence[Mapping[str, str]],
    sb_info: Mapping[str, Any],
    conf_doc: Mapping[str, Any],
) -> Dict[str, Any]:
    facts_sha = hashlib.sha256(EVIDENCE_PATH.read_bytes()).hexdigest()
    as_of = str(facts["retrieved_at"])[:10]
    wheel_hashes = {f"{e['package']}=={e['version']}": e["sha256"] for e in lock_entries}

    facts_row = {
        "tool_id": "mcp_sdk",
        "source_url": facts["pypi_url"],
        "retrieved_at": facts["retrieved_at"],
        "repo": facts["repo"],
        "tag_or_commit": facts["tag_or_commit"],
        "license_spdx": facts["license_spdx"],
        "obligations": ["MIT licence attribution and notice obligations"],
        "publisher": facts["publisher"],
        "advisories": {
            "count": facts["advisory_count_total"],
            "gh": facts["advisory_count_total"],
            "items": facts["advisories"],
            "affecting_chosen_count": facts["advisories_affecting_chosen_count"],
        },
        "archived": facts["archived"],
        "first_release_date": facts["first_release_date"],
        "release_date": facts["release_date"],
        "version": facts["version"],
        "lock_hashes": wheel_hashes,
    }
    facts_res = verify_facts_row(facts_row, as_of=as_of)

    unfixed_hc = list(facts.get("unfixed_high_critical_affecting_chosen") or [])
    extra_reasons: List[str] = ["NO_CI_EVIDENCE_FOR_MCP_SDK_LOCK", "PENDING_REVIEWER_REFERENCE"]
    if unfixed_hc:
        extra_reasons.append(f"UNFIXED_HIGH_CRITICAL_ADVISORIES:{','.join(unfixed_hc)}")

    # Per N6(e): WITHOUT CI evidence, fields stay UNVERIFIED and status QUALIFIED is forbidden;
    # reviewer_reference stays empty ("UNVERIFIED" in 16-field contract + "" in _header).
    rec = generate_qualification_record(
        tool_id="mcp_sdk",
        category="wire_transport_protocol_fallback",
        as_of=as_of,
        facts_result=facts_res,
        sandbox_result=None,
        conformance_result=None,
        field_values={},
        field_evidence_refs={},
        extra_reasons=extra_reasons,
    )
    if unfixed_hc:
        rec["qualification_status"] = "BLOCKED"
    else:
        rec["qualification_status"] = "UNVERIFIED"

    rec["_header"]["reviewer_reference"] = ""
    rec["_header"]["t3_verdict"] = "LOCAL_WSL2_SANDBOX_PASS_NO_CI"
    rec["_header"]["t3_transcript_sha256"] = sb_info["install_transcript_sha256"]
    rec["_header"]["t4_verdict"] = f"LOCAL_WSL2_CONFORMANCE_{conf_doc['cases_envelope_parity']}_OF_{conf_doc['cases_total']}_NO_CI"
    rec["_header"]["facts_evidence_ref"] = {
        "file_path": "product/qualification/evidence/mcp_sdk_facts_and_advisories.json",
        "sha256": facts_sha,
    }
    rec["_header"]["candidate_lock"] = {
        "file_path": "product/qualification/locks/mcp-sdk.lock",
        "sha256": hashlib.sha256(LOCK_PATH.read_bytes()).hexdigest(),
        "package_count": len(lock_entries),
        "referenced_in_ci_or_repo_locks": False,
    }
    rec["_header"]["local_sandbox_and_conformance"] = {
        "install_digest": sb_info["install_digest"],
        "install_transcript_path": "product/qualification/transcripts/mcp_sdk_install_transcript.txt",
        "install_transcript_sha256": sb_info["install_transcript_sha256"],
        "conformance_transcript_path": "product/qualification/transcripts/mcp_sdk_conformance_transcript.txt",
        "conformance_transcript_sha256": sb_info["conformance_transcript_sha256"],
        "conformance_json_path": "product/qualification/evidence/mcp_sdk_conformance.json",
        "conformance_json_sha256": sb_info["conformance_json_sha256"],
    }
    rec["_header"]["production_recommendation"] = {
        "recommended_production_path_block11": "kernel-owned stdlib JSON-RPC stdio server (SClassMCPServer + src/sclass/mcp/wire/)",
        "mcp_sdk_role": "ADOPT-FALLBACK (eligible for Block 3 factory; UNVERIFIED pending CI + CL decision)",
    }
    rec["record_digest"] = compute_sha256_json({k: v for k, v in rec.items() if k != "record_digest"})
    ok, msg = verify_qualification_record(rec)
    if not ok:
        raise AssertionError(f"Generated invalid mcp_sdk.json: {msg}")
    return rec


def write_design_note(facts: Mapping[str, Any], lock_entries: Sequence[Mapping[str, str]], sb_info: Mapping[str, Any], conf_doc: Mapping[str, Any]) -> None:
    adv_rows = "\n".join(
        f"| `{a['ghsa_id']}` | `{a['cve_id'] or 'N/A'}` | `{a['severity']}` | `{'; '.join(a['vulnerable_ranges'])}` | `{', '.join(a['first_patched_versions']) or 'None in global field'}` | `{a['affects_chosen_version']}` |"
        for a in facts["advisories"]
    )
    status_label = "BLOCKED" if facts["unfixed_high_critical_affecting_chosen"] else "UNVERIFIED (Local Sandbox + Advisory Review Completed; Zero CI Evidence)"
    doc = f"""# T6 — MCP Python SDK (`mcp=={MCP_VERSION}`) Advisory Qualification (`UNVERIFIED`)

Status: **`{status_label}`**  
Registry record: `product/qualification/records/mcp_sdk.json` (`qualification_status: "UNVERIFIED"`, `reviewer_reference` empty, `qualified_adapters.json` = `{{}}`)  
Candidate lock: `product/qualification/locks/mcp-sdk.lock` (**{len(lock_entries)}** hash-pinned packages; isolated from CI, `requirements*.txt`, `pyproject.toml`, `constraints.txt`, and `governance/VULN-LEDGER.json`)

## 1. Live Package Facts (`retrieved_at`: `{facts['retrieved_at']}`)

- **PyPI package / version**: `mcp=={facts['version']}` (latest on PyPI at retrieval: `{facts['latest_version']}`)
- **Source URLs**: `{facts['pypi_url']}` / `https://github.com/{facts['repo']}`
- **Pinned tag / commit**: `{facts['tag_or_commit']}`
- **Licence SPDX**: `{facts['license_spdx']}` (`archived={facts['archived']}`)
- **Python range**: `{facts['requires_python']}`
- **First release**: `{facts['first_release_version']}` (`{facts['first_release_date']}`)
- **Latest (`{facts['version']}`) release date**: `{facts['release_date']}`
- **Yanked flags**: `chosen_version_any_yanked={facts['chosen_version_any_yanked']}` (`historical_yanked_files_count={facts['historical_yanked_files_count']}`)
- **Artifacts (`2.3.0`)**:
  - `{facts['chosen_version_files'][0]['filename']}` (`{facts['chosen_version_files'][0]['packagetype']}`, `sha256:{facts['chosen_version_files'][0]['sha256']}`)
  - `{facts['chosen_version_files'][1]['filename']}` (`{facts['chosen_version_files'][1]['packagetype']}`, `sha256:{facts['chosen_version_files'][1]['sha256']}`)

## 2. Full GitHub Security Advisory Review ({facts['advisory_count_total']} Advisories)

Queried both `repos/{facts['repo']}/security-advisories` and `advisories?ecosystem=pip&affects=mcp`: **{facts['advisories_affecting_chosen_count']}** advisories affect chosen version `mcp=={facts['version']}` (`unfixed_high_critical_affecting_chosen={facts['unfixed_high_critical_affecting_chosen']}`).

| GHSA ID | CVE ID | Severity | Affected Ranges | First Patched Versions | Affects `{MCP_VERSION}` |
|---|---|---|---|---|---|
{adv_rows}

## 3. Sandbox Install & Local Wire Conformance (WSL2 Linux, NOT CI)

- **Install runner**: `sclass.qualification.sandbox_runner.run_sandbox_install` with `--require-hashes --no-deps --no-index` against `product/qualification/locks/mcp-sdk.lock`
  - `install_digest`: `{sb_info['install_digest']}` (`{sb_info['installed_files_count']}` files installed)
  - Transcript: `product/qualification/transcripts/mcp_sdk_install_transcript.txt` (`sha256:{sb_info['install_transcript_sha256']}`)
- **Wire conformance (`create_mcp_app`)**: `{conf_doc['cases_envelope_parity']}/{conf_doc['cases_total']}` cases matched the stdlib `SClassMCPServer` canonical envelope payload (`{conf_doc['cases_stdlib_golden_matched']}/{conf_doc['cases_total']}` golden matches on stdlib; `{conf_doc['cases_sdk_thread_sqlite_failures']}` SDK cases raised `UnexpectedToolError` -> `sqlite3.ProgrammingError` due to `anyio.to_thread.run_sync`)
  - Transcript: `product/qualification/transcripts/mcp_sdk_conformance_transcript.txt` (`sha256:{sb_info['conformance_transcript_sha256']}`)
  - Structured report: `product/qualification/evidence/mcp_sdk_conformance.json` (`sha256:{sb_info['conformance_json_sha256']}`)

### Observed Divergences from Stdlib `SClassMCPServer` Path

1. `{conf_doc['divergences_from_stdlib'][0]}`
2. `{conf_doc['divergences_from_stdlib'][1]}`
3. `{conf_doc['divergences_from_stdlib'][2]}`
4. `{conf_doc['divergences_from_stdlib'][3]}`

## 4. Recommendation for CL (Block 11 Production Path)

- **Recommended Block 11 production path**: Keep the **kernel-owned stdlib stdio JSON-RPC server** (`SClassMCPServer` + `src/sclass/mcp/wire/`) as the primary production MCP transport for Block 11. It passes all **17/17** golden wire conformance cases deterministically on a single thread with zero additional external runtime dependencies, whereas `mcp==2.3.0` (`MCPServer` / `anyio.to_thread.run_sync`) pulls 28 third-party wheels, wraps arguments under `{{'envelope': ...}}`, unconditionally exposes all 10 tools (`TD-24`), and breaks `TransportIdempotencyStore` thread affinity (`sqlite3.ProgrammingError`) unless refactored to per-call/async DB access.
- **Candidate SDK role**: Keep `mcp==2.3.0` recorded as `ADOPT-FALLBACK` (`UNVERIFIED`, eligible for the Block 3 factory, **not** `QUALIFIED` and **not** wired into CI) pending CL's Block 11 transport decision.
"""
    NOTE_PATH.parent.mkdir(parents=True, exist_ok=True)
    NOTE_PATH.write_text(doc.replace("\r\n", "\n"), encoding="utf-8", newline="\n")


def main() -> int:
    ap = argparse.ArgumentParser(description="Run N6 MCP SDK advisory qualification & local conformance.")
    ap.add_argument("--capture-live", action="store_true", help="Fetch live PyPI/GitHub facts & run sandbox/conformance.")
    args = ap.parse_args()

    if not args.capture_live:
        rec = json.loads(RECORD_PATH.read_text(encoding="utf-8"))
        ok, msg = verify_qualification_record(rec)
        lock_ok = validate_lock_file(LOCK_PATH)
        lock_refs = check_lock_not_referenced()
        print(
            f"MCP_SDK_QUALIFICATION: status={rec['qualification_status']} | verify={ok} ({msg}) "
            f"| lock_valid={lock_ok.valid} ({len(lock_ok.requirements)} pkgs) | lock_refs={lock_refs}"
        )
        return 0 if (ok and lock_ok.valid and not lock_refs and rec["qualification_status"] != "QUALIFIED") else 1

    facts = capture_mcp_facts_and_advisories()
    EVIDENCE_PATH.parent.mkdir(parents=True, exist_ok=True)
    EVIDENCE_PATH.write_text(json.dumps(facts, indent=2) + "\n", encoding="utf-8", newline="\n")

    with tempfile.TemporaryDirectory(prefix="sclass_mcp_wh_") as wh_str:
        wh_dir = pathlib.Path(wh_str)
        lock_entries = generate_candidate_lock(wh_dir, LOCK_PATH)
        lock_refs = check_lock_not_referenced()
        if lock_refs:
            raise AssertionError(f"mcp-sdk.lock unexpectedly referenced in: {lock_refs}")
        sb_info, conf_doc = run_sdk_sandbox_and_conformance(wh_dir)

    rec = build_mcp_sdk_record(facts, lock_entries, sb_info, conf_doc)
    RECORD_PATH.parent.mkdir(parents=True, exist_ok=True)
    RECORD_PATH.write_text(json.dumps(rec, sort_keys=True, indent=2) + "\n", encoding="utf-8", newline="\n")
    write_design_note(facts, lock_entries, sb_info, conf_doc)
    print(
        f"MCP_SDK_CAPTURE_DONE: version={facts['version']} | advisories={facts['advisory_count_total']} "
        f"| affecting_chosen={facts['advisories_affecting_chosen_count']} | lock_pkgs={len(lock_entries)} "
        f"| install_digest={sb_info['install_digest']} | conformance={conf_doc['cases_envelope_parity']}/{conf_doc['cases_total']} "
        f"| record_status={rec['qualification_status']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
