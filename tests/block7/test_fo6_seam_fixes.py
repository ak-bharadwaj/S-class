"""Public-path, zero-mock tests for Block 7 pre-merge seam fixes (FO6).

Covers:
- MCP server FO5 G5/G8 parity (`load_qualified_adapters` + `.sclass/knowledge/policy.json`)
- CLI `audit export` EventStore digest preservation & error handling
- CLI `pack resolve` `known_check_ids` enforcement
- CLI `pack activate` FO5 G9 empty `stack_id` (no `"python-backend"` fallback)
- `PD-CH6-014` nested record hardening (forged/missing status, nested QUALIFIED, VERIFIED without context)
- `evaluate_all_knowledge_gates` -> `verify_and_resolve_pack` `revocation_records` parity (`PD-CH6-012`)
- `evaluate_f5_gate` R34-01 direct-call guard (rejects `str`/`bytes`/`sha256:abc`/`SHA256:abc`/zero; accepts opaque tokens)
"""

from __future__ import annotations

import json
import os
import pathlib
import shutil
import subprocess
import sys

import pytest

from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY, sha256_prefixed
from sclass.guidance.steppack import DEFAULT_COMPILER_VERSION, CompiledStepPackResult, compute_compiler_digest
from sclass.knowledge.digest import compute_manifest_signing_bytes
from sclass.knowledge.qualification import OSS_QUALIFICATION_FIELDS, build_pack_qualification_record
from sclass.knowledge.verify import verify_and_resolve_pack
from sclass.lifecycle.knowledge_gates import (
    KNOWN_CHECK_IDS,
    evaluate_all_knowledge_gates,
    produce_pd_ch6_014_oss_qualification_record,
)
from sclass.mcp import SClassMCPServer
from sclass.product.audit_export import export_audit_bundle, write_audit_bundle
from sclass.product.gate_evaluator import evaluate_f5_gate
from sclass.product.registry_adapters import evaluate_pd_f5_004
from tests.block6.test_6e_t0_vertical_slice import _write_rehearsal_bundle
from tests.helpers.block7_packs import generate_rehearsal_publisher
from tests.helpers.qualification_helpers import test_only_registry_authority

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
_PY_PACK = _REPO_ROOT / "packs" / "python-backend"
_EGM_PACK = _REPO_ROOT / "packs" / "egm-review"


def _cli_env() -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONPATH"] = f"{_REPO_ROOT / 'src'}:{_REPO_ROOT}"
    return env


def _copy_signed_pack(tmp_path: pathlib.Path, name: str, mutate: dict | None = None):
    d = tmp_path / name
    priv, tp = generate_rehearsal_publisher(d / "keys")
    ws = d / "ws"
    pd = ws / "packs" / "python-backend"
    shutil.copytree(_PY_PACK, pd)
    shutil.copytree(_EGM_PACK, ws / "packs" / "egm-review")
    (pd / "PACK-SIGNATURE-PENDING.md").unlink(missing_ok=True)
    m = json.loads((pd / "pack.json").read_text(encoding="utf-8"))
    m.pop("signature", None)
    if mutate:
        for k, v in mutate.items():
            m[k] = v
    m["publisher_key_ref"] = "rehearsal-pub-1"
    m["signature"] = "ed25519:" + priv.sign(compute_manifest_signing_bytes(m)).hex()
    (pd / "pack.json").write_text(json.dumps(m, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return ws, pd, tp


# --- 1. MCP server FO5 G5 / G8 parity ---


def test_mcp_resolver_ignores_unverified_qualified_adapters_and_reads_policy_json(tmp_path: pathlib.Path) -> None:
    ws = tmp_path / "mcp_ws"
    (ws / "packs").mkdir(parents=True)
    shutil.copytree(_PY_PACK, ws / "packs" / "python-backend")

    # Tampered/unverified qualified_adapters.json must NOT be trusted via raw json.loads (FO5 G5)
    qa_dir = ws / "product" / "qualification"
    qa_dir.mkdir(parents=True)
    (qa_dir / "qualified_adapters.json").write_text(
        json.dumps({"adapters": {"pytest": {"status": "QUALIFIED"}, "ruff": {"status": "QUALIFIED"}}}),
        encoding="utf-8",
    )

    # .sclass/knowledge/policy.json floors must be enforced (FO5 G8)
    pol_dir = ws / ".sclass" / "knowledge"
    pol_dir.mkdir(parents=True)
    (pol_dir / "policy.json").write_text(
        json.dumps({"mandatory_checks": [], "floors": {"min_ind": 3}}),
        encoding="utf-8",
    )

    srv = SClassMCPServer(workspace_root=ws, db_path=str(ws / "mcp.sqlite"))
    pins = srv.wire_router._resolve_current_pins()
    assert pins is not None
    assert pins["resolution_status"] == "QUARANTINED"
    assert pins["trusted"] is False
    assert any("weakened_floors:min_ind:absent<3" in r for r in pins["reasons"])

    # Also verify malformed policy.json falls back cleanly without crashing
    (pol_dir / "policy.json").write_text("{corrupt", encoding="utf-8")
    pins_bad = srv.wire_router._resolve_current_pins()
    assert pins_bad is not None
    assert pins_bad["trusted"] is False


# --- 2. CLI audit export preserves EventStore digest & handles ValueError ---


def test_cli_audit_export_preserves_event_store_digest_and_rejects_corrupt_bundle(tmp_path: pathlib.Path) -> None:
    es_dig = sha256_prefixed(b"fo6-event-store-head")
    src_bundle = export_audit_bundle([], workspace_id="ws-fo6", event_store_digest=es_dig)
    # Remove any top-level shortcut to verify fallback to sources["EventStore"]["digest"]
    src_bundle.pop("event_store_digest", None)
    assert src_bundle["sources"]["EventStore"]["digest"] == es_dig

    src_path = tmp_path / "src.json"
    out_path = tmp_path / "out.json"
    write_audit_bundle(src_bundle, src_path)

    proc = subprocess.run(
        [sys.executable, "-m", "sclass.cli", "audit", "export", "--source-bundle", str(src_path), "--out", str(out_path)],
        capture_output=True,
        text=True,
        env=_cli_env(),
    )
    assert proc.returncode == 0, proc.stderr
    exported = json.loads(out_path.read_text(encoding="utf-8"))
    assert exported["sources"]["EventStore"]["digest"] == es_dig
    assert exported["sources"]["EventStore"]["digest"] != "GENESIS"

    # Corrupt JSON bundle fails closed cleanly (exit non-zero, no Python traceback)
    bad_path = tmp_path / "bad.json"
    bad_path.write_text("{not-json", encoding="utf-8")
    proc_bad = subprocess.run(
        [sys.executable, "-m", "sclass.cli", "audit", "export", "--source-bundle", str(bad_path), "--out", str(tmp_path / "o2.json")],
        capture_output=True,
        text=True,
        env=_cli_env(),
    )
    assert proc_bad.returncode != 0
    assert "Traceback" not in proc_bad.stderr


# --- 3. CLI pack resolve enforces known_check_ids & pack activate removes python-backend fallback ---


def test_cli_pack_resolve_flags_unknown_overlay_check(tmp_path: pathlib.Path) -> None:
    ov = tmp_path / "org.json"
    ov.write_text(json.dumps({"add_checks": ["PD-NO-SUCH-FO6"]}), encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, "-m", "sclass.cli", "pack", "resolve", "--org-overlay", str(ov)],
        capture_output=True,
        text=True,
        env=_cli_env(),
    )
    assert proc.returncode == 0, proc.stderr
    out = json.loads(proc.stdout)
    assert "PD-NO-SUCH-FO6" not in out["effective_checks"]
    assert any("unknown_check:PD-NO-SUCH-FO6" in c for c in out["rejected_conflicts"])


def test_cli_pack_activate_empty_stack_id_no_python_backend_fallback(tmp_path: pathlib.Path) -> None:
    ws, pd, tp = _copy_signed_pack(tmp_path, "empty_stack", {"supported_stack_ids": []})
    v = verify_and_resolve_pack(pd, workspace_root=ws, trusted_publishers_path=tp, known_check_ids=KNOWN_CHECK_IDS)
    scope = f"pack:activate:python-backend:{v.pack.computed_content_digest}"
    auth_path = _write_rehearsal_bundle(tmp_path / "auth", authority_mode="REHEARSAL", scope=scope)

    # Build a 16-field QUALIFIED record scoped specifically to stack_id="python-backend".
    # Under FO5 G9, empty supported_stack_ids resolves to "" (NOT "python-backend"), so activation MUST refuse.
    qual_rec = {
        "status": "QUALIFIED",
        "qualification_status": "QUALIFIED",
        "pack_id": "python-backend",
        "version": str(v.pack.version),
        "kernel_version": "6.0.1",
        "stack_id": "python-backend",
        "adapter_families": list(v.stack_pack.declared_families),
        "install_digest": str(v.pack.computed_content_digest),
        "record_digest": str(v.pack.manifest_bytes_digest),
        **{
            f: "ev-ref"
            for f in OSS_QUALIFICATION_FIELDS
            if f not in ("qualification_status", "install_digest", "record_digest")
        },
    }
    qpath = tmp_path / "qual.json"
    qpath.write_text(json.dumps([qual_rec]), encoding="utf-8")

    proc = subprocess.run(
        [
            sys.executable, "-m", "sclass.cli", "--workspace", str(ws), "pack", "activate", "python-backend",
            "--packs-dir", str(ws / "packs"),
            "--authority", str(auth_path),
            "--rehearsal",
            "--trusted-publishers", str(tp),
            "--qualification-record", str(qpath),
        ],
        capture_output=True,
        text=True,
        env=_cli_env(),
    )
    assert proc.returncode != 0
    payload = json.loads(proc.stdout)
    assert payload["status"] == "MISSING[PD-CH6-003]"
    assert payload["scope_specific_qualification"] is False


# --- 4. PD-CH6-014 nested record hardening ---


def test_pd_ch6_014_hardens_nested_status_qualified_and_uncontextualized_verified(tmp_path: pathlib.Path) -> None:
    auth = test_only_registry_authority()

    # Honest UNVERIFIED record remains SATISFIED (CL L8 #1 Option A)
    honest = build_pack_qualification_record(pack_id="python-backend", version="0.1.0")
    out_ok, _ = produce_pd_ch6_014_oss_qualification_record(honest, authority=auth)
    assert out_ok.state.value == "SATISFIED"

    # Forged nested field status -> MISSING
    forged_st = json.loads(json.dumps(honest))
    forged_st["fields"]["security_review"] = {"status": "TAMPERED", "evidence_ref": ""}
    out_tampered, _ = produce_pd_ch6_014_oss_qualification_record(forged_st, authority=auth)
    assert out_tampered.state.value == "MISSING"

    # Missing nested field status -> MISSING
    missing_st = json.loads(json.dumps(honest))
    missing_st["fields"]["security_review"] = {"evidence_ref": "some/path"}
    out_miss_st, _ = produce_pd_ch6_014_oss_qualification_record(missing_st, authority=auth)
    assert out_miss_st.state.value == "MISSING"

    # VERIFIED without resolver context (pack_dir/workspace_root/known_digests all omitted) -> MISSING
    verified_no_ctx = json.loads(json.dumps(honest))
    verified_no_ctx["fields"]["security_review"] = {"status": "VERIFIED", "evidence_ref": "does/not/exist.txt"}
    out_no_ctx, _ = produce_pd_ch6_014_oss_qualification_record(verified_no_ctx, authority=auth)
    assert out_no_ctx.state.value == "MISSING"

    # VERIFIED with real file in pack_dir -> SATISFIED
    (tmp_path / "sec.txt").write_text("reviewed", encoding="utf-8")
    verified_real = json.loads(json.dumps(honest))
    verified_real["fields"]["security_review"] = {"status": "VERIFIED", "evidence_ref": "sec.txt"}
    out_real, _ = produce_pd_ch6_014_oss_qualification_record(verified_real, pack_dir=tmp_path, authority=auth)
    assert out_real.state.value == "SATISFIED"

    # Nested top-level status/qualification_status="QUALIFIED" without digests MUST NOT bypass
    # _check_qualified_oss_digests (covers both and status-only [M0162]).
    for mode in ("both", "status_only"):
        nested_qual = json.loads(json.dumps(honest))
        nested_qual["status"] = "QUALIFIED"
        if mode == "both":
            nested_qual["qualification_status"] = "QUALIFIED"
        else:
            nested_qual.pop("qualification_status", None)
        nested_qual["fields"]["install_digest"] = {"status": "UNVERIFIED", "evidence_ref": None}
        nested_qual["fields"]["record_digest"] = {"status": "UNVERIFIED", "evidence_ref": None}
        out_nq, _ = produce_pd_ch6_014_oss_qualification_record(nested_qual, authority=auth)
        assert out_nq.state.value == "MISSING", f"expected MISSING for mode={mode}, got {out_nq.state.value}"

    # Top-level qualification_status="QUALIFIED" forwarded into flattened record when omitted from
    # nested fields and paired with verified canonical digests (kills M0163).
    inst_dig = sha256_prefixed(b"install-dig-m0163")
    rec_dig = sha256_prefixed(b"record-dig-m0163")
    top_qstat_only = json.loads(json.dumps(honest))
    top_qstat_only.pop("status", None)
    top_qstat_only["qualification_status"] = "QUALIFIED"
    top_qstat_only["fields"].pop("qualification_status", None)
    top_qstat_only["fields"]["install_digest"] = {"status": "VERIFIED", "evidence_ref": inst_dig}
    top_qstat_only["fields"]["record_digest"] = {"status": "VERIFIED", "evidence_ref": rec_dig}
    out_qso, _ = produce_pd_ch6_014_oss_qualification_record(
        top_qstat_only,
        known_digests={inst_dig, rec_dig},
        authority=auth,
    )
    assert out_qso.state.value == "SATISFIED"


# --- 5. revocation_records parity into verify_and_resolve_pack / PD-CH6-012 ---


def test_evaluate_all_forwards_transient_revocation_records_to_pd_ch6_012(tmp_path: pathlib.Path) -> None:
    auth = test_only_registry_authority()
    ws, pd, tp = _copy_signed_pack(tmp_path, "rev_parity")
    v_ok = verify_and_resolve_pack(pd, workspace_root=ws, trusted_publishers_path=tp, known_check_ids=KNOWN_CHECK_IDS)
    dig = v_ok.pack.computed_content_digest
    sp = CompiledStepPackResult(
        gate_output="SATISFIED",
        reason_code="OK",
        detail="ok",
        step_pack_digest=sha256_prefixed(b"sp-rev"),
        anchors=(
            ("task_ref", "T1"),
            ("phase", "P0"),
            ("state_binding_digest", sha256_prefixed(b"sb-rev")),
            ("selected_skill_pack_digests", (dig,)),
        ),
        compiler_digest=compute_compiler_digest(DEFAULT_COMPILER_VERSION),
    )

    # Without revocation -> PD-CH6-012 SATISFIED
    outs_ok, _, _ = evaluate_all_knowledge_gates(
        workspace_root=ws, pack_dir=pd, trusted_publishers_path=tp,
        step_packs=[sp], known_check_ids=KNOWN_CHECK_IDS, authority=auth,
    )
    assert outs_ok["PD-CH6-012"].state.value == "SATISFIED"

    # With transient revocation_records -> BOTH PD-CH6-003 AND PD-CH6-012 fail closed (MISSING)
    rev = [{"pack_id": "python-backend", "version": str(v_ok.pack.version), "effective": True, "source": "test"}]
    outs_rev, _, ksec_rev = evaluate_all_knowledge_gates(
        workspace_root=ws, pack_dir=pd, trusted_publishers_path=tp,
        step_packs=[sp], revocation_records=rev, known_check_ids=KNOWN_CHECK_IDS, authority=auth,
    )
    assert ksec_rev["packs"][0]["projection_state"] == "REVOKED"
    assert outs_rev["PD-CH6-003"].state.value == "MISSING"
    assert outs_rev["PD-CH6-012"].state.value == "MISSING"


# --- 6. R34-01 direct evaluate_f5_gate guard (rejects malformed sha256:/64-char/str/bytes; preserves opaque) ---


@pytest.mark.parametrize(
    "bad_val",
    [
        "abc",  # bare str (must not iterate chars)
        b"abc",  # bare bytes
        ["sha256:abc"],
        ["SHA256:abc"],
        ["sha256:" + "0" * 64],
        ["0" * 64],
        ["A" * 64],
        [],
    ],
)
def test_r34_01_evaluate_f5_gate_rejects_invalid_relevant_input_digests(bad_val) -> None:
    res = evaluate_f5_gate(
        phase="P5",
        canonical_state_binding={"state_binding_digest": sha256_prefixed(b"sb")},
        pinned_guidance={"guidance_digest": sha256_prefixed(b"gd")},
        policy_version="1",
        evaluator_version="1",
        evaluation_instant="2027-01-01T00:00:00Z",
        relevant_input_digests=bad_val,
        caller_authority=QUALIFIED_EVALUATOR_BOUNDARY,
        require_relevant_input_digests=True,
    )
    assert res.product_gate.state.value == "MISSING"
    assert res.product_gate.must_id == "PD-F5-004"


@pytest.mark.parametrize("good_val", [["VS-2", "T-2", "E-2"], ["abc"], [sha256_prefixed(b"ok")]])
def test_r34_01_evaluate_f5_gate_accepts_opaque_and_canonical_digests(good_val) -> None:
    res = evaluate_f5_gate(
        phase="P5",
        canonical_state_binding={"state_binding_digest": sha256_prefixed(b"sb")},
        pinned_guidance={"guidance_digest": sha256_prefixed(b"gd")},
        policy_version="1",
        evaluator_version="1",
        evaluation_instant="2027-01-01T00:00:00Z",
        relevant_input_digests=good_val,
        caller_authority=QUALIFIED_EVALUATOR_BOUNDARY,
        require_relevant_input_digests=True,
    )
    assert res.product_gate.state.value == "SATISFIED"
    # Cross-MUST unexpected key rejection on PD-F5-004 adapter (kills registry_adapters-M0960)
    bad_ev = {
        "phase": "P5",
        "canonical_state_binding": {"state_binding_digest": sha256_prefixed(b"sb")},
        "pinned_guidance": {"guidance_digest": sha256_prefixed(b"gd")},
        "policy_version": "1",
        "evaluator_version": "1",
        "evaluation_instant": "2027-01-01T00:00:00Z",
        "relevant_input_digests": good_val,
        "caller_authority": QUALIFIED_EVALUATOR_BOUNDARY,
        "timeout_ms": 100,
    }
    bad_ev.pop("caller_authority", None)
    bad_out = evaluate_pd_f5_004(bad_ev, authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert bad_out.state.value == "MISSING"
    assert "unexpected key 'timeout_ms'" in bad_out.detail
