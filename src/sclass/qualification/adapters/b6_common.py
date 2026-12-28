"""Shared protocol-v1, bwrap sandbox, and strict parsing helpers for Block 6 adapters."""
from __future__ import annotations

import hashlib
import json
import pathlib
import platform
import shutil
import subprocess
import sys
import uuid
from typing import Any, Callable, Dict, Mapping, Optional, Sequence, Tuple

ADAPTER_PROTOCOL_VERSION = "1.0"
ADAPTER_VERDICTS = frozenset({"PASS", "FAIL", "MISSING"})


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def compute_adapter_digest(file_path: str, version: str) -> str:
    src = pathlib.Path(file_path).resolve().read_bytes().replace(b"\r\n", b"\n")
    return sha256_bytes(src + f"\nversion={version}\n".encode("utf-8"))


def compute_env_digest() -> str:
    payload = json.dumps(
        {"python": sys.version, "platform": platform.platform(), "machine": platform.machine()},
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return sha256_bytes(payload)


def _reject_dup_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in pairs:
        if k in out:
            raise ValueError(f"duplicate JSON key: {k!r}")
        out[k] = v
    return out


def _reject_nan(token: str) -> Any:
    raise ValueError(f"non-standard JSON constant: {token!r}")


def parse_strict_json(raw: str) -> Any:
    """Parse JSON strictly rejecting duplicate object keys and NaN/Infinity."""
    if type(raw) is not str or not raw.strip():
        raise ValueError("empty or non-string JSON input")
    return json.loads(raw, object_pairs_hook=_reject_dup_keys, parse_constant=_reject_nan)


def _is_hex64(val: object) -> bool:
    if type(val) is not str:
        return False
    s = val[7:] if val.startswith("sha256:") else val
    return len(s) == 64 and all(c in "0123456789abcdef" for c in s) and s.strip("0") != ""


def make_response(
    *,
    request_id: str,
    adapter_id: str,
    adapter_version: str,
    adapter_digest: str,
    category: str,
    input_digest: str,
    target_snapshot_digest: str,
    verdict: str,
    canonical_output: Mapping[str, Any],
    binary_digest: str = "UNAVAILABLE",
    claim_class: str = "EVIDENCE_CANDIDATE",
    gate_admissible: bool = True,
    reason: str = "",
) -> Dict[str, Any]:
    if verdict not in ADAPTER_VERDICTS:
        raise ValueError(f"invalid adapter verdict: {verdict!r}")
    return {
        "protocol_version": ADAPTER_PROTOCOL_VERSION,
        "request_id": request_id,
        "result_id": f"{adapter_id}-{uuid.uuid4().hex}",
        "adapter_id": adapter_id,
        "adapter_version": adapter_version,
        "adapter_digest": adapter_digest,
        "binary_digest": binary_digest,
        "category": category,
        "input_digest": input_digest,
        "target_snapshot_digest": target_snapshot_digest,
        "environment_digest": compute_env_digest(),
        "verdict": verdict,
        "claim_class": claim_class,
        "gate_admissible": gate_admissible if verdict != "MISSING" else False,
        "reason": reason,
        "canonical_output": dict(canonical_output),
    }


def missing_response(
    *,
    request_id: str,
    adapter_id: str,
    adapter_version: str,
    adapter_digest: str,
    category: str,
    input_digest: str,
    target_snapshot_digest: str,
    reason: str,
    claim_class: str = "EVIDENCE_CANDIDATE",
) -> Dict[str, Any]:
    return make_response(
        request_id=request_id,
        adapter_id=adapter_id,
        adapter_version=adapter_version,
        adapter_digest=adapter_digest,
        category=category,
        input_digest=input_digest,
        target_snapshot_digest=target_snapshot_digest,
        verdict="MISSING",
        canonical_output={},
        claim_class=claim_class,
        gate_admissible=False,
        reason=reason,
    )


def handle_structured_request(
    raw_request: str,
    *,
    adapter_id: str,
    adapter_version: str,
    adapter_digest: str,
    category: str,
    parse_payload: Callable[[Mapping[str, Any]], Tuple[str, Dict[str, Any], str]],
    claim_class: str = "EVIDENCE_CANDIDATE",
    gate_admissible: bool = True,
) -> Dict[str, Any]:
    """Validate protocol-v1 request envelope and dispatch to structured output parser."""
    try:
        req = parse_strict_json(raw_request)
    except (ValueError, TypeError) as exc:
        return missing_response(
            request_id="", adapter_id=adapter_id, adapter_version=adapter_version,
            adapter_digest=adapter_digest, category=category, input_digest="",
            target_snapshot_digest="", reason=f"malformed_request:{exc}", claim_class=claim_class,
        )
    if not isinstance(req, dict):
        return missing_response(
            request_id="", adapter_id=adapter_id, adapter_version=adapter_version,
            adapter_digest=adapter_digest, category=category, input_digest="",
            target_snapshot_digest="", reason="request_not_object", claim_class=claim_class,
        )
    req_id = req.get("request_id")
    in_dig = req.get("input_digest")
    snap_dig = req.get("target_snapshot_digest")
    if req.get("protocol_version") != ADAPTER_PROTOCOL_VERSION:
        return missing_response(
            request_id=req_id if type(req_id) is str else "", adapter_id=adapter_id,
            adapter_version=adapter_version, adapter_digest=adapter_digest, category=category,
            input_digest="", target_snapshot_digest="", reason="unsupported_protocol_version",
            claim_class=claim_class,
        )
    if type(req_id) is not str or not req_id.strip() or not _is_hex64(in_dig) or not _is_hex64(snap_dig):
        return missing_response(
            request_id=req_id if type(req_id) is str else "", adapter_id=adapter_id,
            adapter_version=adapter_version, adapter_digest=adapter_digest, category=category,
            input_digest=in_dig if type(in_dig) is str else "",
            target_snapshot_digest=snap_dig if type(snap_dig) is str else "",
            reason="invalid_identity_binding", claim_class=claim_class,
        )
    payload = req.get("payload")
    if not isinstance(payload, dict):
        return missing_response(
            request_id=req_id, adapter_id=adapter_id, adapter_version=adapter_version,
            adapter_digest=adapter_digest, category=category, input_digest=in_dig,
            target_snapshot_digest=snap_dig, reason="missing_payload", claim_class=claim_class,
        )
    verdict, output, reason = parse_payload(payload)
    if verdict == "MISSING":
        return missing_response(
            request_id=req_id, adapter_id=adapter_id, adapter_version=adapter_version,
            adapter_digest=adapter_digest, category=category, input_digest=in_dig,
            target_snapshot_digest=snap_dig, reason=reason, claim_class=claim_class,
        )
    return make_response(
        request_id=req_id, adapter_id=adapter_id, adapter_version=adapter_version,
        adapter_digest=adapter_digest, category=category, input_digest=in_dig,
        target_snapshot_digest=snap_dig, verdict=verdict, canonical_output=output,
        binary_digest=str(payload.get("binary_digest") or "UNAVAILABLE"),
        claim_class=claim_class, gate_admissible=gate_admissible, reason=reason,
    )


def run_in_bwrap(
    argv: Sequence[str],
    *,
    cwd: pathlib.Path,
    timeout_s: int = 30,
    allow_network: bool = False,
    require_sandbox: bool = True,
) -> Dict[str, Any]:
    """Execute an engine command inside real bubblewrap (fail-closed when unavailable)."""
    bwrap_bin = shutil.which("bwrap")
    if require_sandbox and bwrap_bin is None:
        return {"ok": False, "reason": "bwrap_unavailable", "stdout": "", "stderr": "", "returncode": None}
    if not argv or not shutil.which(argv[0]) and not pathlib.Path(argv[0]).is_file():
        return {"ok": False, "reason": "missing_binary", "stdout": "", "stderr": "", "returncode": None}
    work = str(cwd.resolve())
    cmd: list[str]
    if bwrap_bin is not None:
        cmd = [
            bwrap_bin,
            "--ro-bind", "/", "/",
            "--dev", "/dev",
            "--proc", "/proc",
            "--tmpfs", "/tmp",
            *(("--ro-bind", str(pathlib.Path(sys.prefix).absolute()), str(pathlib.Path(sys.prefix).absolute())) if pathlib.Path("/tmp") in pathlib.Path(sys.prefix).absolute().parents else ()),
            "--bind", work, work,
            "--unshare-pid",
            "--die-with-parent",
            "--chdir", work,
        ]
        if not allow_network:
            cmd.append("--unshare-net")
        cmd.append("--")
        cmd.extend(argv)
    else:
        cmd = list(argv)
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s, check=False)
    except subprocess.TimeoutExpired:
        return {"ok": False, "reason": "timeout", "stdout": "", "stderr": "", "returncode": None}
    except OSError as exc:
        return {"ok": False, "reason": f"exec_error:{exc}", "stdout": "", "stderr": "", "returncode": None}
    return {
        "ok": True,
        "reason": "",
        "stdout": proc.stdout,
        "stderr": proc.stderr,
        "returncode": proc.returncode,
    }


def check_freshness(
    response: Mapping[str, Any],
    *,
    expected_input_digest: str,
    expected_snapshot_digest: str,
) -> bool:
    """A3 stale-evidence check: bound digests must match exactly."""
    return (
        response.get("input_digest") == expected_input_digest
        and response.get("target_snapshot_digest") == expected_snapshot_digest
    )


def detect_differential_disagreement(adapter_verdict: str, reference_verdict: str) -> bool:
    """A2 differential check: return True when adapter disagrees with independent oracle."""
    return adapter_verdict != reference_verdict


def execute_engine_in_bwrap(
    argv: Sequence[str],
    *,
    cwd: pathlib.Path,
    request_id: str,
    input_digest: str,
    target_snapshot_digest: str,
    payload_key: str,
    handle_request: Callable[[str], Dict[str, Any]],
    adapter_id: str,
    adapter_version: str,
    adapter_digest: str,
    category: str,
    output_file: Optional[pathlib.Path] = None,
    claim_class: str = "EVIDENCE_CANDIDATE",
    timeout_s: int = 30,
    require_sandbox: bool = True,
) -> Dict[str, Any]:
    """Run an engine inside real bwrap and feed structured output into the adapter envelope."""
    proc = run_in_bwrap(
        argv, cwd=cwd, timeout_s=timeout_s, allow_network=False, require_sandbox=require_sandbox
    )
    if not proc["ok"]:
        return missing_response(
            request_id=request_id,
            adapter_id=adapter_id,
            adapter_version=adapter_version,
            adapter_digest=adapter_digest,
            category=category,
            input_digest=input_digest,
            target_snapshot_digest=target_snapshot_digest,
            reason=str(proc["reason"]),
            claim_class=claim_class,
        )
    if output_file is not None:
        if not output_file.is_file():
            return missing_response(
                request_id=request_id,
                adapter_id=adapter_id,
                adapter_version=adapter_version,
                adapter_digest=adapter_digest,
                category=category,
                input_digest=input_digest,
                target_snapshot_digest=target_snapshot_digest,
                reason="missing_structured_output",
                claim_class=claim_class,
            )
        raw_out = output_file.read_text(encoding="utf-8")
    else:
        raw_out = str(proc["stdout"])
    exe = shutil.which(argv[0]) if argv else None
    bin_path = pathlib.Path(exe) if exe else (pathlib.Path(argv[0]) if argv else None)
    bin_dig = "sha256:" + sha256_bytes(bin_path.read_bytes()) if (bin_path is not None and bin_path.is_file()) else "UNAVAILABLE"
    env = json.dumps(
        {
            "protocol_version": ADAPTER_PROTOCOL_VERSION,
            "request_id": request_id,
            "input_digest": input_digest,
            "target_snapshot_digest": target_snapshot_digest,
            "payload": {payload_key: raw_out, "binary_digest": bin_dig},
        }
    )
    return handle_request(env)
