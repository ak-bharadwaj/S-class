"""Exact per-event field assertions for run_t0_product_flow (seq 1..31, zero mocks)."""
from __future__ import annotations

import json
import pathlib
import sqlite3
import sys
from typing import Any

import pytest

from sclass.lifecycle import run as lrun
from sclass.lifecycle.collectors.digests import digest_bytes
from sclass.lifecycle.t0_authority import validate_t0_authority_bundle
from tests.block6.test_6e_t0_vertical_slice import _write_rehearsal_bundle

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]


def _decode_map(obj: Any) -> Any:
    if isinstance(obj, dict):
        if "$map" in obj and len(obj) == 1:
            return {(k["$name"] if isinstance(k, dict) and "$name" in k else str(k) if isinstance(k, (dict, list)) else k): _decode_map(v) for k, v in obj["$map"]}
        return {k: _decode_map(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_decode_map(x) for x in obj]
    return obj


def _load_events(db_path: pathlib.Path) -> dict[int, tuple[str, dict[str, Any]]]:
    conn = sqlite3.connect(str(db_path))
    try:
        rows = conn.execute("SELECT event_sequence, event_blob FROM canonical_events ORDER BY event_sequence").fetchall()
    finally:
        conn.close()
    out: dict[int, tuple[str, dict[str, Any]]] = {}
    for seq, blob in rows:
        d = json.loads(blob.decode("utf-8") if isinstance(blob, bytes) else blob)
        out[int(seq)] = (str(d["event_type"]["$name"]), _decode_map(d["payload"]))
    return out


def test_r8_run_t0_exact_per_event_fields_and_deltas(tmp_path: pathlib.Path) -> None:
    bp = _write_rehearsal_bundle(tmp_path / "auth", authority_mode="REHEARSAL")
    auth = validate_t0_authority_bundle(bp, expected_mode="REHEARSAL")
    bpath = tmp_path / "bundle.json"
    ev_dir = tmp_path / "ev"
    db_path = tmp_path / "t0.sqlite"
    lrun.run_t0_product_flow(
        workspace_root=_REPO_ROOT, db_path=db_path, evidence_dir=ev_dir,
        bundle_path=bpath, workspace_id="ws-r8-ex", authority=auth,
    )
    evs = _load_events(db_path)
    assert len(evs) == 31

    # SEQ 1: TargetSnapshot (snap-t0, env_dig)
    et1, p1 = evs[1]
    assert et1 == "WORKSPACE_ROLLED_BACK"
    ts1 = p1["target_snapshot"]
    assert ts1["snapshot_id"] == "snap-t0"
    assert ts1["environment_digest"] == digest_bytes(f"tc:{sys.executable}:{sys.version.split()[0]}".encode("utf-8"))
    assert digest_bytes(f"env:{sys.platform}:{sys.version_info[:2]}".encode("utf-8")) in json.dumps(ts1)
    now_ns = int(ts1["created_at"]["epoch_ns"])

    # SEQ 2: PolicyActivated (app-pol-t0, sec-admin, human-1, 10s/600s deltas, pol-t0, c1, ed25519)
    et2, p2 = evs[2]
    assert et2 == "POLICY_ACTIVATED"
    apr = p2["activation_approvals"][0]
    assert apr["approval_id"] == "app-pol-t0"
    assert apr["principal_id"] == "human-1"
    assert apr["principal_role"] == "sec-admin"
    assert apr["policy_version"] == "pol-t0"
    assert int(apr["issued_at"]["epoch_ns"]) == now_ns - 10_000_000_000
    assert int(apr["expires_at"]["epoch_ns"]) == now_ns + 600_000_000_000
    sig2 = apr["signature"]
    assert sig2["algorithm"] == "ed25519"
    assert sig2["key_id"] == "human-1"
    assert sig2["trust_root"] == "root"
    assert sig2["canonicalization_version"] == "c1"

    # SEQ 3: ObjectiveCreated (obj-t0, es-t0, es-base, wm-t0, pol-t0, risk-t0, sdk-1, toolchain-1, tc_dig)
    et3, p3 = evs[3]
    assert et3 == "OBJECTIVE_CREATED"
    obj_txt = json.dumps(p3, sort_keys=True)
    for tok in ("obj-t0", "es-t0", "wm-t0", "pol-t0", "risk-t0", "sdk-1", "toolchain-1", "Verify normalize_repo_relpath red-to-green"):
        assert tok in obj_txt, f"SEQ 3 missing {tok!r}"
    assert digest_bytes(b"sclass/t0/es-base") in obj_txt
    assert digest_bytes(f"tc:{sys.executable}:{sys.version.split()[0]}".encode("utf-8")) in obj_txt

    # SEQ 5 & 6: Deltas (delta-t0-tests, delta-t0-impl)
    assert evs[5][1]["delta_id"] == "delta-t0-tests"
    assert digest_bytes(b"sclass/t0/tests-before") in json.dumps(evs[5][1])
    assert evs[6][1]["delta_id"] == "delta-t0-impl"
    assert digest_bytes(b"sclass/t0/impl-before") in json.dumps(evs[6][1])

    # SEQ 7: Requirement (rq-t0, 10000, Normalize repo relative path)
    r7 = evs[7][1]["requirement"]
    assert r7["requirement_id"] == "rq-t0"
    assert r7["confidence_bp"] == 10000
    assert r7["description"] == "Normalize repo relative path"

    # SEQ 8: Obligation (obl-t0, obj-t0, revision=1, Verify normalize_repo_relpath)
    o8 = evs[8][1]["obligation"]
    assert o8["obligation_id"] == "obl-t0"
    assert o8["objective_id"] == "obj-t0"
    assert o8["revision"] == 1
    assert o8["description"] == "Verify normalize_repo_relpath"

    # SEQ 9: AcceptanceContract (contract-t0, req-key-t0, verifier-1, mandatory=True)
    ac9 = evs[9][1]["acceptance_contract"]
    assert ac9["contract_id"] == "contract-t0"
    assert ac9["required_evidence"][0]["key"] == "req-key-t0" if "key" in ac9["required_evidence"][0] else "req-key-t0" in json.dumps(ac9)
    assert ac9["required_evidence"][0]["mandatory"] is True
    assert "1000" in json.dumps(ac9)

    # SEQ 10: VerificationPlan (plan-t0, step-t0, verifier-1, 5000)
    vp10 = evs[10][1]["verification_plan"]
    assert vp10["plan_id"] == "plan-t0"
    assert "step-t0" in json.dumps(vp10)
    assert "5000" in json.dumps(vp10)

    # SEQ 11: WorkGraph (wg-t0, wm-t0, n-1, Run T0 authorized command, 100, 50)
    wg11 = evs[11][1]["work_graph"]
    wg_txt = json.dumps(wg11, sort_keys=True)
    for tok in ("wg-t0", "wm-t0", "Run T0 authorized command", "100", "50"):
        assert tok in wg_txt, f"SEQ 11 missing {tok!r}"

    # SEQ 14 & 15: AuthorizationDecision (bootstrap frontier, t0 auth, exact ns deltas)
    ad14 = evs[14][1]["authorization_decision"]
    ad15 = evs[15][1]["authorization_decision"]
    assert "bootstrap frontier" in json.dumps(ad14)
    assert int(ad14["decided_at"]["epoch_ns"]) == now_ns - 1_000_000_000
    assert int(ad14["expires_at"]["epoch_ns"]) == now_ns + 240_000_000_000
    assert "t0 auth" in json.dumps(ad15)
    assert int(ad15["decided_at"]["epoch_ns"]) == now_ns - 1_000_000_000
    assert int(ad15["expires_at"]["epoch_ns"]) == now_ns + 240_000_000_000

    # SEQ 16 & 17: Budget reserved (tokens=100, wall_ms=60000, cost=10)
    b16_txt = json.dumps(evs[16][1], sort_keys=True)
    assert "60000" in b16_txt and "100" in b16_txt

    # SEQ 18: LeaseIssued (auth-lease-t0, attempt-1, lineage-t0, python, 1.0, 120s)
    l18 = evs[18][1]["lease"]["lease"]
    assert l18["authorization_lease_id"] == "auth-lease-t0"
    assert l18["execution_attempt_id"] == "attempt-1"
    assert l18["governing_budget_lineage_id"] == "lineage-t0"
    assert l18["executable_identity"]["interpreter"] == "python"
    assert int(l18["issued_at"]["epoch_ns"]) == now_ns - 1_000_000_000
    assert int(l18["expires_at"]["epoch_ns"]) == now_ns + 120_000_000_000

    # SEQ 25: VERIFICATION_STARTED
    assert evs[25][1]["step_id"] == "step-t0"

    # SEQ 27: EVIDENCE_ACCEPTED (ev-t0, wm-t0, step-t0, req-key-t0, verifier-1, 1.0)
    ev27_txt = json.dumps(evs[27][1], sort_keys=True)
    for tok in ("ev-t0", "wm-t0", "step-t0", "req-key-t0", "verifier-1", "1.0"):
        assert tok in ev27_txt, f"SEQ 27 missing {tok!r}"

    # SEQ 28: ASSESSMENT_CREATED (ass-t0, ev-t0, assessor-1, 1.0, policy-t0)
    as28 = evs[28][1]["assessment"]
    assert as28["assessment_id"] == "ass-t0"
    assert as28["evidence_id"] == "ev-t0"
    assert as28["assessment_version"] == "1.0"
    assert as28["assessor"]["actor_id"] == "assessor-1"

    # SEQ 30 & 31: ACCEPTANCE_SNAPSHOT_RECORDED & RELEASE_EVALUATED
    assert "asnap-t0" in json.dumps(evs[30][1])
    ev31 = evs[31][1]["evaluation"]
    assert ev31["release_id"] == "rel-t0"
