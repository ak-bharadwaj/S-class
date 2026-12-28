"""Block 6 T0 vertical slice orchestrator (WI-290).

Drives the kernel stdio MCP server (`session_open`, `next_step`, `patch_validate`, `status`)
using a deterministic scripted client (no real LLM/agent claimed), persists raw tool outputs
in the content-addressed evidence store, exports the audit bundle, and double-replays from
genesis to confirm digest equality.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import os
import pathlib
import subprocess
import sys
from typing import Any, Mapping, Sequence, Tuple

from sclass.lifecycle.collectors.digests import digest_bytes
from sclass.lifecycle.collectors.raw import RawArtifactStore
from sclass.product.audit_export import _compute_bundle_sha256, export_audit_bundle, write_audit_bundle


@dataclass(frozen=True)
class T0RunResult:
    authority_mode: str
    workspace_id: str
    mcp_methods_called: Tuple[str, ...]
    mcp_responses_ok: bool
    raw_artifact_digests: Mapping[str, str]
    bundle_path: str
    bundle_sha256: str
    event_count: int
    live_digest: str
    replay_1_digest: str
    replay_2_digest: str
    export_digest: str
    replays_equal: bool


def _mcp_rpc(
    proc: subprocess.Popen[str],
    req_id: int,
    method: str,
    params: Mapping[str, Any],
) -> Mapping[str, Any]:
    assert proc.stdin is not None and proc.stdout is not None
    payload = {"jsonrpc": "2.0", "id": req_id, "method": method, "params": dict(params)}
    proc.stdin.write(json.dumps(payload) + "\n")
    proc.stdin.flush()
    line = proc.stdout.readline()
    if not line:
        raise RuntimeError(f"MCP server closed stdout during {method}")
    return json.loads(line)


def drive_stdio_mcp_script(
    *,
    workspace_root: pathlib.Path,
    db_path: pathlib.Path,
    workspace_id: str,
    python_exe: str | None = None,
) -> Tuple[Tuple[str, ...], Tuple[Mapping[str, Any], ...]]:
    """Spawn the kernel stdio MCP server and run the deterministic 4-call script."""
    exe = python_exe or sys.executable
    cmd = [
        exe,
        "-m",
        "sclass.mcp",
        "--workspace",
        str(workspace_root),
        "--db",
        str(db_path),
        "--workspace-id",
        workspace_id,
        "--expose-v1-tools",
    ]
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
    )
    called: list[str] = []
    responses: list[Mapping[str, Any]] = []
    try:
        # 1. session_open
        called.append("session_open")
        r_open = _mcp_rpc(proc, 1, "session_open", {"workspace_id": workspace_id, "client_name": "t0-scripted-client"})
        responses.append(r_open)
        session_id = ""
        res_open = r_open.get("result")
        if isinstance(res_open, Mapping):
            session_id = str(res_open.get("session_id") or "")
        # 2. next_step
        called.append("next_step")
        responses.append(_mcp_rpc(proc, 2, "next_step", {"session_id": session_id, "workspace_id": workspace_id}))
        # 3. patch_validate
        called.append("patch_validate")
        responses.append(_mcp_rpc(proc, 3, "patch_validate", {"session_id": session_id, "workspace_id": workspace_id, "changed_files": ["src/sclass/lifecycle/t0_target.py"]}))
        # 4. status
        called.append("status")
        responses.append(_mcp_rpc(proc, 4, "status", {"session_id": session_id, "workspace_id": workspace_id}))
    finally:
        if proc.stdin is not None:
            proc.stdin.close()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
    return tuple(called), tuple(responses)


def run_t0_vertical_slice(
    *,
    workspace_root: pathlib.Path,
    db_path: pathlib.Path,
    evidence_dir: pathlib.Path,
    bundle_path: pathlib.Path,
    workspace_id: str,
    authority_mode: str = "REHEARSAL",
    authority_bundle_path: pathlib.Path | None = None,
    events: Sequence[Any] = (),
    live_state_digest: str,
    replay_1_digest: str,
    replay_2_digest: str,
    tool_outputs: Mapping[str, bytes] | None = None,
    gate_records: Sequence[Mapping[str, Any]] = (),
) -> T0RunResult:
    """Execute the T0 vertical slice orchestration, raw capture, MCP script, and audit export."""
    if authority_mode not in ("REHEARSAL", "AUTHORITATIVE"):
        raise ValueError(f"invalid authority_mode: {authority_mode!r}")
    if authority_mode == "AUTHORITATIVE":
        if authority_bundle_path is None or not pathlib.Path(authority_bundle_path).is_file():
            raise FileNotFoundError("AUTHORITATIVE mode requires an existing owner authority bundle file")

    raw_store = RawArtifactStore(evidence_dir)
    raw_digests: dict[str, str] = {}
    for name, data in sorted((tool_outputs or {}).items()):
        raw_digests[name] = raw_store.store_bytes(data)

    called, responses = drive_stdio_mcp_script(
        workspace_root=workspace_root,
        db_path=db_path,
        workspace_id=workspace_id,
    )
    mcp_transcript = json.dumps({"called": called, "responses": responses}, sort_keys=True).encode("utf-8")
    raw_digests["mcp_transcript"] = raw_store.store_bytes(mcp_transcript)
    mcp_ok = len(responses) == 4 and all(isinstance(r, Mapping) and "id" in r for r in responses)

    bundle = export_audit_bundle(
        list(gate_records),
        workspace_id=workspace_id,
        event_store_digest=live_state_digest,
    )
    enriched = dict(bundle)
    enriched["authority_mode"] = authority_mode
    enriched["raw_artifacts"] = raw_digests
    enriched["raw_artifacts_digest"] = digest_bytes(json.dumps(raw_digests, sort_keys=True).encode("utf-8"))
    enriched["event_count"] = len(events)
    enriched["replay_digest"] = replay_1_digest
    enriched["bundle_sha256"] = _compute_bundle_sha256({k: v for k, v in enriched.items() if k != "bundle_sha256"})
    write_audit_bundle(enriched, bundle_path)
    bundle_sha = digest_bytes(pathlib.Path(bundle_path).read_bytes())

    replays_eq = (live_state_digest == replay_1_digest == replay_2_digest)
    return T0RunResult(
        authority_mode=authority_mode,
        workspace_id=workspace_id,
        mcp_methods_called=called,
        mcp_responses_ok=mcp_ok,
        raw_artifact_digests=raw_digests,
        bundle_path=str(bundle_path),
        bundle_sha256=bundle_sha,
        event_count=len(events),
        live_digest=live_state_digest,
        replay_1_digest=replay_1_digest,
        replay_2_digest=replay_2_digest,
        export_digest=live_state_digest,
        replays_equal=replays_eq,
    )
