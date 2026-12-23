"""X3 Session S3: Exact-outcome mutation-kill & branch-closure tests for sclass.qualification.f10_validation."""
from __future__ import annotations

import importlib.util
import math
import os
import pathlib
import subprocess
import sys

from sclass.qualification import f10_validation as f10

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
MOD_PATH = REPO_ROOT / "src" / "sclass" / "qualification" / "f10_validation.py"


def _valid_limits() -> dict[str, object]:
    return {
        "latency_soft_s": 60.0,
        "cpu_s": 60.0,
        "memory_bytes": 1073741824,
        "tokens": 200000,
        "max_executions": 4,
        "hard_stop_s": 120.0,
    }


def test_f10_validation_import_time_and_fallback_import_branch() -> None:
    expected = {
        "latency_soft_s": 60.0,
        "cpu_s": 60.0,
        "memory_bytes": 1073741824,
        "tokens": 200000,
        "max_executions": 4,
        "hard_stop_s": 120.0,
    }
    assert dict(f10.DEFAULT_RESOURCE_LIMITS) == expected

    # Subprocess with only src on PYTHONPATH hits the ImportError fallback branch (L24-L26).
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO_ROOT / "src")
    code = (
        "import sclass.qualification.f10_validation as f10\n"
        f"assert dict(f10.DEFAULT_RESOURCE_LIMITS) == {expected!r}\n"
    )
    proc = subprocess.run([sys.executable, "-B", "-c", code], cwd=str(REPO_ROOT), env=env, capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"{proc.stdout}\n{proc.stderr}"

    # Isolated exec_module probe with sclass_semantics_v6_0_1 temporarily hidden covers L24-L26 in C11.
    probe_name = "_sclass_f10_validation_cov_probe"
    orig_sem = sys.modules.pop("sclass_semantics_v6_0_1", None)
    orig_path = list(sys.path)
    conf_str = str(REPO_ROOT / "10-CONFORMANCE")
    try:
        sys.path[:] = [p for p in sys.path if p != conf_str]
        spec = importlib.util.spec_from_file_location(probe_name, MOD_PATH)
        assert spec is not None and spec.loader is not None
        probe = importlib.util.module_from_spec(spec)
        sys.modules[probe_name] = probe
        spec.loader.exec_module(probe)
        assert dict(probe.DEFAULT_RESOURCE_LIMITS) == expected
    finally:
        sys.modules.pop(probe_name, None)
        sys.path[:] = orig_path
        if orig_sem is not None:
            sys.modules["sclass_semantics_v6_0_1"] = orig_sem


def test_canonical_json_and_sha256_default_str() -> None:
    import json
    p = pathlib.Path("some/file.txt")
    c = f10.canonical_json({"b": p, "a": 1})
    assert c == f'{{"a":1,"b":{json.dumps(str(p))}}}'
    d = f10.compute_sha256_json({"b": p, "a": 1})
    assert len(d) == 64 and d != "0" * 64


def test_validate_resource_limits_all_branches() -> None:
    assert f10.validate_resource_limits(None) == (False, ("MISSING_RESOURCE_LIMITS",))
    assert f10.validate_resource_limits({}) == (False, ("MISSING_RESOURCE_LIMITS",))
    assert f10.validate_resource_limits("bad") == (False, ("MISSING_RESOURCE_LIMITS",))

    ok, reasons = f10.validate_resource_limits(_valid_limits())
    assert (ok, reasons) == (True, ())

    # Missing limit
    m = _valid_limits()
    m.pop("cpu_s")
    assert f10.validate_resource_limits(m) == (False, ("MISSING_LIMIT:cpu_s",))

    # Bool rejected
    b = _valid_limits()
    b["tokens"] = True
    assert f10.validate_resource_limits(b) == (False, ("INVALID_LIMIT_TYPE:tokens",))

    # Float rejected for int_only field
    fi = _valid_limits()
    fi["memory_bytes"] = 1024.0
    assert f10.validate_resource_limits(fi) == (False, ("INVALID_LIMIT_TYPE:memory_bytes",))

    # String rejected for float/int field
    sf = _valid_limits()
    sf["latency_soft_s"] = "60"
    assert f10.validate_resource_limits(sf) == (False, ("INVALID_LIMIT_TYPE:latency_soft_s",))

    # Non-positive / NaN / Inf rejected
    for bad_val in (0, -1, math.nan, math.inf):
        nb = _valid_limits()
        nb["hard_stop_s"] = bad_val
        assert f10.validate_resource_limits(nb) == (False, ("NON_POSITIVE_OR_UNBOUNDED_LIMIT:hard_stop_s",))

    # Exceeds default rejected without override, allowed with override
    ex = _valid_limits()
    ex["max_executions"] = 5
    assert f10.validate_resource_limits(ex, policy_override_authorized=False) == (
        False,
        ("LIMIT_EXCEEDS_DEFAULT_WITHOUT_OVERRIDE:max_executions",),
    )
    assert f10.validate_resource_limits(ex, policy_override_authorized=True) == (True, ())


def test_build_and_verify_non_agent_approval_set_all_branches() -> None:
    payload = f10.build_approval_context_payload(
        requester_principal_id="alice",
        approver_principal_id="bob",
        adapter_digest="deadbeef",
    )
    aset = payload["approval_set"]
    ctx = payload["approval_context"]
    assert aset["set_id"] == "ASET-S2-1"
    assert aset["workspace_id"] == "ws-s2"
    assert aset["policy_version"] == "1.0"
    assert aset["target_digest"] == f"sha256:{'a' * 64}"
    assert aset["scope_digest"].startswith("sha256:") and len(aset["scope_digest"]) == 71
    assert aset["required_principals"] == 1
    apr = aset["approvals"][0]
    assert apr["approval_id"] == "APR-S2-1"
    assert apr["principal_role"] == "security-reviewer"
    assert apr["issued_at_ns"] == 1_700_000_000_000_000_000
    assert apr["expires_at_ns"] == 1_900_000_000_000_000_000
    assert ctx["at_epoch_ns"] == 1_750_000_000_000_000_000
    assert apr["signature"] == {
        "algorithm": "ed25519",
        "key_id": "key-bob",
        "trust_root": "sclass-root",
        "canonicalization_version": "c1",
        "signature_hex": "ab" * 64,
    }

    assert f10.verify_non_agent_approval_set(aset, ctx) == (True, "ApprovalSet VALID (non-agent authority)")

    # Invalid context / set
    assert f10.verify_non_agent_approval_set(aset, None) == (False, "Missing or invalid approval_context")
    assert f10.verify_non_agent_approval_set("bad", ctx) == (False, "Missing or invalid approval_set")

    # Empty requester
    bad_req = {**aset, "requester_principal_id": "   "}
    assert f10.verify_non_agent_approval_set(bad_req, ctx) == (False, "Invalid requester_principal_id in approval_set")

    # Empty approvals
    no_aprs = {**aset, "approvals": []}
    assert f10.verify_non_agent_approval_set(no_aprs, ctx) == (False, "ApprovalSet has no ApprovalRecord entries")

    # Non-mapping ApprovalRecord
    bad_rec = {**aset, "approvals": ["not-dict"]}
    assert f10.verify_non_agent_approval_set(bad_rec, ctx) == (False, "Malformed ApprovalRecord")

    # Missing signature
    no_sig = {**aset, "approvals": [{k: v for k, v in apr.items() if k != "signature"}]}
    assert f10.verify_non_agent_approval_set(no_sig, ctx) == (False, "Missing signature block in ApprovalRecord")

    # Malformed ApprovalSet triggers exception path
    bad_kind = {**aset, "kind": "NOT_A_KIND"}
    ok_bk, msg_bk = f10.verify_non_agent_approval_set(bad_kind, ctx)
    assert ok_bk is False
    assert msg_bk.startswith("Malformed ApprovalSet/ApprovalRecord:")

    # Direct ApprovalSet object input
    aset_obj = f10.ApprovalSet(
        set_id=aset["set_id"],
        kind=f10.ApprovalKind(aset["kind"]),
        workspace_id=aset["workspace_id"],
        target_digest=f10.Digest(aset["target_digest"]),
        policy_version=aset["policy_version"],
        scope_digest=f10.Digest(aset["scope_digest"]),
        required_principals=1,
        approvals=(
            f10.ApprovalRecord(
                approval_id=apr["approval_id"],
                kind=f10.ApprovalKind(apr["kind"]),
                principal_id=apr["principal_id"],
                principal_role=apr["principal_role"],
                workspace_id=apr["workspace_id"],
                target_digest=f10.Digest(apr["target_digest"]),
                policy_version=apr["policy_version"],
                scope_digest=f10.Digest(apr["scope_digest"]),
                issued_at=f10.UtcInstant(apr["issued_at_ns"]),
                expires_at=f10.UtcInstant(apr["expires_at_ns"]),
                signature=f10.SignatureBlock(
                    algorithm="ed25519",
                    key_id="key-bob",
                    trust_root="sclass-root",
                    canonicalization_version="c1",
                    signature=bytes.fromhex("ab" * 64),
                ),
            ),
        ),
        requester_principal_id="alice",
    )
    assert f10.verify_non_agent_approval_set(aset_obj, ctx) == (True, "ApprovalSet VALID (non-agent authority)")

    # Agent requester, agent approver principal_id, agent approver role
    agent_req = f10.build_approval_context_payload(
        requester_principal_id="agent-1", approver_principal_id="bob", adapter_digest="sha256:" + "a" * 64
    )
    assert f10.verify_non_agent_approval_set(agent_req["approval_set"], agent_req["approval_context"]) == (
        False,
        "Agent cannot act as adapter registration authority",
    )
    agent_pid = f10.build_approval_context_payload(
        requester_principal_id="alice", approver_principal_id="Agent-2", adapter_digest="sha256:" + "a" * 64
    )
    assert f10.verify_non_agent_approval_set(agent_pid["approval_set"], agent_pid["approval_context"]) == (
        False,
        "Agent approval record rejected for adapter registration",
    )
    agent_role = f10.build_approval_context_payload(
        requester_principal_id="alice",
        approver_principal_id="bob",
        approver_role="agent",
        adapter_digest="sha256:" + "a" * 64,
    )
    assert f10.verify_non_agent_approval_set(agent_role["approval_set"], agent_role["approval_context"]) == (
        False,
        "Agent approval record rejected for adapter registration",
    )

    # Invalid context fields (each one individually)
    for bad_ctx in (
        {**ctx, "valid_signature_ids": "not-seq"},
        {**ctx, "principal_directory": ["not-map"]},
        {**ctx, "at_epoch_ns": "not-int"},
        {**ctx, "required_principals": "not-int"},
    ):
        assert f10.verify_non_agent_approval_set(aset, bad_ctx) == (False, "Invalid approval_context fields")

    # Failed validate_approval_set (empty valid_signature_ids)
    ok_inv, msg_inv = f10.verify_non_agent_approval_set(aset, {**ctx, "valid_signature_ids": []})
    assert ok_inv is False
    assert msg_inv.startswith("ApprovalSet validation failed:")


def test_differential_and_stale_evidence_checks() -> None:
    assert f10.detect_differential_disagreement({"a": 1}, {"a": 1}, {"b": 2}, {"b": 2}) == (
        True,
        "Differential results agree",
    )
    assert f10.detect_differential_disagreement({"a": 1}, {"a": 2}, {"b": 2}, {"b": 2}) == (
        False,
        "Canonicalized output semantics disagree",
    )
    assert f10.detect_differential_disagreement({"a": 1}, {"a": 1}, {"b": 2}, {"b": 3}) == (
        False,
        "Evidence/provenance bindings disagree",
    )

    assert f10.check_stale_evidence("", "abc") == (False, "MISSING_ADAPTER_DIGEST")
    assert f10.check_stale_evidence("abc", "") == (False, "MISSING_ADAPTER_DIGEST")
    assert f10.check_stale_evidence("abc", "def") == (False, "STALE_EVIDENCE_AFTER_DIGEST_CHANGE")
    assert f10.check_stale_evidence("abc", "abc") == (True, "EVIDENCE_FRESH")
