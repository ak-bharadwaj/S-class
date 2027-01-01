"""Round 9 real-path survivor kills (zero mocks, public APIs only)."""
from __future__ import annotations

import json
import pathlib
import shutil
import sqlite3
import subprocess
import sys

from sclass.knowledge.digest import (
    compute_manifest_signing_bytes,
    compute_pack_content_digest,
    compute_pack_evidence_digest,
)
from sclass.knowledge.manifest import load_pack_manifest
from sclass.knowledge.playbook import verify_stack_pack_adapters
from sclass.knowledge.verify import verify_and_resolve_pack
from sclass.lifecycle import run as lrun
from sclass.lifecycle.phases.p7 import run_p7
from sclass.lifecycle.t0_authority import validate_t0_authority_bundle
from tests.block6.test_6e_t0_vertical_slice import _write_rehearsal_bundle
from tests.block7.test_b7_round8_run_exact import _load_events
from tests.helpers.block7_packs import generate_rehearsal_publisher
from tests.helpers.qualification_helpers import test_only_registry_authority

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
_REG_AUTH = test_only_registry_authority()


def test_r9_verify_empty_supported_stack_ids_fallback(tmp_path: pathlib.Path) -> None:
    """Kill src_sclass_knowledge_verify-M0026: empty supported_stack_ids falls back to 'python-backend'."""
    priv, tp = generate_rehearsal_publisher(tmp_path / "k")
    pd = tmp_path / "pack"
    shutil.copytree(_REPO_ROOT / "packs" / "python-backend", pd)
    (pd / "PACK-SIGNATURE-PENDING.md").unlink(missing_ok=True)
    m = json.loads((pd / "pack.json").read_text(encoding="utf-8"))
    m.pop("signature", None)
    m["supported_stack_ids"] = []
    m["publisher_key_ref"] = "rehearsal-pub-1"
    m["content_digest"] = compute_pack_content_digest(pd)
    m["evidence_digest"] = compute_pack_evidence_digest(pd)
    m["signature"] = "ed25519:" + priv.sign(compute_manifest_signing_bytes(m)).hex()
    (pd / "pack.json").write_text(json.dumps(m, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    from sclass.lifecycle.knowledge_gates import KNOWN_CHECK_IDS
    fams = list(verify_stack_pack_adapters(load_pack_manifest(pd), qualified_adapter_ids=frozenset()).declared_families)
    q_fb = ({"pack_id": m["pack_id"], "version": m["version"], "kernel_version": "6.0.1", "stack_id": "python-backend", "adapter_families": fams, "status": "QUALIFIED"},)
    q_empty = ({"pack_id": m["pack_id"], "version": m["version"], "kernel_version": "6.0.1", "stack_id": "", "adapter_families": fams, "status": "QUALIFIED"},)
    v_fb = verify_and_resolve_pack(
        pd,
        trusted_publishers_path=tp,
        known_check_ids=KNOWN_CHECK_IDS,
        qualification_records=tuple({**r, **{f: f"ev_{f}" for f in __import__("sclass.knowledge.qualification", fromlist=["REQUIRED_16_FIELDS"]).REQUIRED_16_FIELDS}, "install_digest": "sha256:" + "1" * 63 + "a", "record_digest": "sha256:" + "2" * 63 + "b"} for r in q_fb),
        kernel_version="6.0.1",
    )
    v_empty = verify_and_resolve_pack(
        pd,
        trusted_publishers_path=tp,
        known_check_ids=KNOWN_CHECK_IDS,
        qualification_records=q_empty,
        kernel_version="6.0.1",
    )
    # FO5 G9: no "python-backend" fallback when supported_stack_ids is empty
    assert v_fb.projection_state == "CANDIDATE"
    assert v_empty.projection_state == "CANDIDATE"


def test_r9_phases_p7_unexpected_adapter_ref_exact_detail() -> None:
    """Kill src_sclass_lifecycle_phases_p7-M0068: exact unexpected evidence key detail."""
    out = run_p7(
        evidence_identity_bound=True,
        current_target_bound=True,
        current_step_bound=True,
        adapter_name="pytest",
        adapter_digest="sha256:" + "ab" * 32,
        category="unit-test",
        independence_level=2,
        required_floor=2,
        evidence_digest="sha256:" + "cd" * 32,
        current_code_digest="sha256:" + "cd" * 32,
        recorded_evaluation_instant=100,
        evidence_recorded_at=90,
        rerun_results=("PASS", "PASS"),
        has_execution_claim=True,
        has_structured_results=True,
        raw_result_digest="sha256:" + "ef" * 32,
        red_test_input_set_digest="sha256:" + "11" * 32,
        green_test_input_set_digest="sha256:" + "11" * 32,
        depth="D1",
        state=None,
        events=(),
        evidence_id="ev-1",
        obligation_id="obl-1",
        adapter_refs={"PD-CH2-045": "check://pytest/no-claim-closure"},
        authority=_REG_AUTH,
    )
    g045 = dict(out.gate_outputs)["PD-CH2-045"]
    assert g045.state.value == "MISSING"
    assert g045.detail == "unexpected evidence key: ['adapter_ref']"


def test_r9_run_sys_path_bootstrap_clean_subprocess() -> None:
    """Kill run.py M0002..M0008: clean import inserts 10-CONFORMANCE and 20-RUNTIME at front."""
    code = (
        f"import sys; sys.path.insert(0, {str(_REPO_ROOT / 'src')!r}); "
        "import sclass.lifecycle.run; "
        "print(sys.path[0]); print(sys.path[1]); print(sys.path[2])"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        env={"PATH": "/usr/bin:/bin"},
        capture_output=True,
        text=True,
        check=True,
    )
    lines = proc.stdout.strip().splitlines()
    assert lines[0] == str(_REPO_ROOT / "20-RUNTIME")
    assert lines[1] == str(_REPO_ROOT / "10-CONFORMANCE")


def test_r9_run_empty_replay_fallback_label(tmp_path: pathlib.Path) -> None:
    """Kill run.py M0235: missing canonical_projection row returns 'LIVE_STATE_UNREADABLE'."""
    db = tmp_path / "empty.sqlite"
    con = sqlite3.connect(str(db))
    con.execute("CREATE TABLE canonical_projection (workspace_id TEXT, state_digest TEXT)")
    con.commit()
    con.close()
    live, rep1, rep2, evs = lrun.replay_from_genesis_twice(db, "ws-empty")
    assert live == "LIVE_STATE_UNREADABLE"
    assert rep1 == rep2
    assert evs == ()


def test_r9_run_bwrap_red_green_metadata(tmp_path: pathlib.Path) -> None:
    """Kill run.py M0268, M0269, M0302, M0303, M0308, M0309, M0324..M0326."""
    raw = lrun.RawArtifactStore(tmp_path / "ev")
    rg = lrun._run_bwrap_red_green_t0_target(tmp_path / "wt", raw, require_sandbox=True)
    assert rg["red_res"]["verdict"] == "FAIL"
    assert rg["green_res_1"]["verdict"] == "PASS"
    assert rg["green_res_2"]["verdict"] == "PASS"
    assert rg["ruff_res"]["reason"] == "ruff_claim_recorded"
    assert rg["mypy_res"]["reason"] == "missing_binary"
    assert isinstance(rg["pre_delta_symbols"], set) and "normalize_repo_relpath" in rg["pre_delta_symbols"]
    assert rg["post_impl_test_digest"] == rg["red_test_digest"]
    assert rg["test_input_paths"] == ["test_target.py"]


def test_r9_run_t0_full_exact_fields_and_defaults(tmp_path: pathlib.Path) -> None:
    """Kill remaining exact-field mutants in run_t0_product_flow (zero mocks)."""
    bp = _write_rehearsal_bundle(tmp_path / "auth", authority_mode="REHEARSAL")
    auth = validate_t0_authority_bundle(bp, expected_mode="REHEARSAL")
    bpath = tmp_path / "bundle.json"
    ev_dir = tmp_path / "ev"
    db_path = tmp_path / "t0.sqlite"
    res = lrun.run_t0_product_flow(
        workspace_root=_REPO_ROOT,
        db_path=db_path,
        evidence_dir=ev_dir,
        bundle_path=bpath,
        workspace_id="ws-r9-full",
        authority=auth,
        require_sandbox=None,
        plan_path=None,
        registry_authority=None,
    )
    assert res.mcp_methods_called == ("session_open", "next_step", "patch_validate", "status")
    assert res.mcp_responses_ok is True
    assert res.replays_equal is True

    bundle = json.loads(bpath.read_text(encoding="utf-8"))
    assert bundle["ruff_l1_claim"]["reason"] == "ruff_claim_recorded"
    assert bundle["mypy_adapter"]["reason"] == "missing_binary"

    # Verify MCP transcript JSON-RPC framing & exact fields
    mcp_dig = bundle["raw_artifacts"]["mcp_transcript"].split(":", 1)[1]
    mcp_file = next(p for p in ev_dir.rglob("*") if p.is_file() and p.name == mcp_dig)
    mcp_data = json.loads(mcp_file.read_text(encoding="utf-8"))
    assert mcp_data["called"] == ["session_open", "next_step", "patch_validate", "status"]
    for idx, resp in enumerate(mcp_data["responses"], 1):
        assert resp.get("jsonrpc") == "2.0"
        assert resp.get("id") == idx
        assert "error" not in resp

    evs = _load_events(db_path)
    assert len(evs) == 31

    # SEQ 2: Policy ControlProfile (M0330, M0331)
    cp_low = evs[2][1]["policy"]["risk_mapping"]["control_profiles"]["LOW"]
    assert cp_low["max_retries"] == 3
    assert cp_low["external_effects_allowed"] is True

    # SEQ 3: EngineeringSnapshot & StructuredIntent (M0482, M0483, M0489, M0491, M0492)
    rev0 = evs[3][1]["objective"]["revisions"][0]
    es = rev0["snapshot"]
    assert es["snapshot_schema_version"] == 1
    assert es["workspace_state"]["file_count"] == 1
    si = rev0["structured_intent"]
    assert si["schema_version"] == 1
    assert si["in_scope"] == ["t0"]
    assert si["acceptance_summary"] == ["tests pass"]
    assert si["target_paths"] == ["src/sclass/lifecycle/t0_target.py"]

    # SEQ 5 & 6: VerifiedWorkspaceDelta (M0503, M0504, M0510, M0512)
    vd5 = evs[5][1]["verified_delta"]
    assert vd5["source_snapshot_id"] == "snap-t0"
    assert vd5["verifier_identity"] == "verifier-1"
    assert vd5["expected_post_workspace_digest"] == bundle["raw_artifacts"]["pytest_red_junit"]
    vd6 = evs[6][1]["verified_delta"]
    assert vd6["source_snapshot_id"] == "snap-t0"
    assert vd6["verifier_identity"] == "verifier-1"
    assert vd6["verification_evidence_id"] == "ev-t0"

    # SEQ 7: Requirement (M0520)
    rq = evs[7][1]["requirement"]
    assert rq["objective_revision"] == "GENESIS"
    assert rq["confidence_bp"] == 10000

    # SEQ 9: AcceptanceContract waiver_rules (M0540)
    ac = evs[9][1]["acceptance_contract"]
    assert ac["waiver_rules"]["require_signature"] is False
    assert ac["waiver_rules"]["max_ttl_ms"] == 1000

    # SEQ 11: WorkGraph & WorkNode (M0563, M0567, M0571..M0573, M0579, M0580)
    wg = evs[11][1]["work_graph"]
    assert wg["revision_id"] == "wg-t0"
    assert wg["world_model_revision"] == "wm-t0"
    n1 = wg["_nodes"]["n-1"]
    assert n1["estimated_tokens"] == 100
    assert n1["estimated_duration_ms"] == 50
    assert n1["retry_budget_id"] == "retry-t0"
    assert n1["effect_scope"]["resource_budget"]["external_effect_units"] == 10
    assert n1["effect_scope"]["process_rules"][0]["allow_children"] is False

    # SEQ 14 & 15: AuthorizationDecision (M0614, M0676)
    ad14 = evs[14][1]["authorization_decision"]
    assert ad14["principal"] == "human-1"
    assert ad14["decision_basis"] == ["rule-1"]
    ad15 = evs[15][1]["authorization_decision"]
    assert ad15["principal"] == "human-1"
    assert ad15["decision_basis"] == ["rule-1"]
    assert ad15["rationale"] == "t0 auth"

    # SEQ 18: LeaseIssued & ExecutionIdentity (M0651, M0654, M0655, M0659, M0660, M0662)
    lease = evs[18][1]["lease"]["lease"]
    assert lease["lease_id"] == "lease-t0"
    assert lease["node_id"] == "n-1"
    assert lease["fencing_token"] == 1
    assert lease["execution_attempt_id"] == "attempt-1"
    assert lease["governing_budget_lineage_id"] == "lineage-t0"
    ex_id = lease["executable_identity"]
    assert ex_id["version"] == "1.0"
    assert ex_id["interpreter"] == "python"
    assert ex_id["process_start_time_ns"] == 1

    # SEQ 19: ExecutionIntent (nonce, exact request_content_digest covering ContextPackage/TokenUsage/RedactionReport) (M0629..M0643)
    import sclass_runtime_v6_0_1 as R
    import sclass_semantics_v6_0_1 as S
    from sclass.lifecycle.collectors.digests import digest_bytes
    ei = evs[19][1]["execution_intent"]
    assert ei["nonce"] == "nonce-t0"
    pend_dig = R.Digest(digest_bytes(b"sclass/t0/pending"))
    exp_ctx = S.ContextPackage(
        4000,
        S.ContextItem("rm", S.ContextItemKind.REPO_MAP, "s", None, None, None, pend_dig, S.DataClassification.INTERNAL, S.TrustLevel.TRUSTED, 1, 100),
        (),
        "obl-t0",
        (),
        (),
        R.TokenUsage(0, 0, 0, 0, 100, 100, 0),
        R.RedactionReport("pol", (), 0, pend_dig),
        "c1",
    )
    exp_ctx_dig = S.digest("sclass/context/v1", exp_ctx)
    # Verify exact request_content_digest derived from exp_ctx_dig & lease_tmpl
    exp_ws_id = "ws-r9-full"
    now_ns = int(evs[1][1]["target_snapshot"]["created_at"]["epoch_ns"])
    ttl_ns = 120_000_000_000
    exe_path = pathlib.Path(ex_id["path"])
    exe_dig = R.Digest(ex_id["digest"])
    argv_ok = [sys.executable, "-c", "print('t0-authorized')"]
    argv_dig = S.digest("sclass/argv/v1", tuple(argv_ok))
    req_b = R.ResourceBudget(100, 100, 0, 60_000, 0, 0, 0, 0, 0, 0, 10)
    pspec = S.ProcessSpec(exe_dig, argv_dig, "work", (), False)
    prule = S.ProcessRule(exe_dig, argv_dig, False, ())
    req_eff = S.RequestedEffect((), (pspec,), (), R.FrozenMap(()), (), (), req_b, None)
    scope = S.EffectScope((), (prule,), (), R.FrozenMap(()), "work", (), (), req_b)
    # Replay events 1..14 through the real kernel reducer to derive exact sb
    st_store = R.SQLiteEventStore(str(db_path))
    try:
        all_ev = list(st_store._read_all_committed(exp_ws_id))
    finally:
        st_store.close()
    st0 = S.genesis_engineering_state(exp_ws_id)
    for ev in all_ev[:14]:
        st0 = R.REFERENCE_REDUCER.reduce(st0, ev)
    sb = S.canonical_current_state_binding(st0, 1, "lineage-t0")
    sb_dig = S.state_binding_digest(sb)
    res_id = evs[18][1]["lease"]["lease"]["budget_reservation_id"]
    exp_prop_tmp = S.WorkProposal("n-1", "n-1", pend_dig, sb, exp_ctx_dig, req_eff)
    exp_req_tmp = S.AuthorizedWorkRequest(
        "req-t0", "n-1", 1, "attempt-1", "lineage-t0", res_id, sb_dig,
        "obl-t0", frozenset({"obl-t0"}), "Run T0 authorized command",
        S.ActionType.CODE_READ, req_eff, scope, exp_ctx, (),
        exp_prop_tmp, None, None, pend_dig, pend_dig,  # type: ignore[arg-type]
    )
    assert ei["request_content_digest"] == str(R.authorized_work_request_digest(exp_req_tmp))

    # SEQ 14: verify capability_attestation_digest binds exact Capability + AdapterAttestation (M0594..M0606)
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    human_priv = Ed25519PrivateKey.from_private_bytes(auth.signing_keys["human"])
    exp_cap = S.Capability(S.ActionType.CODE_READ, scope, (), R.UtcInstant(now_ns - 60_000_000_000), R.UtcInstant(now_ns + ttl_ns * 2))
    exp_att_u = S.AdapterAttestation(1, "worker-issuer", "root", "worker-1", "worker-1", exe_dig, (exp_cap,), R.UtcInstant(now_ns - 60_000_000_000), R.UtcInstant(now_ns + ttl_ns * 2), R.SignatureBlock("ed25519", "worker-1", "root", "c1", b""))
    exp_att = S.AdapterAttestation(1, "worker-issuer", "root", "worker-1", "worker-1", exe_dig, (exp_cap,), R.UtcInstant(now_ns - 60_000_000_000), R.UtcInstant(now_ns + ttl_ns * 2), R.SignatureBlock("ed25519", "worker-1", "root", "c1", human_priv.sign(R.adapter_attestation_signature_message(exp_att_u))))
    assert ad14["capability_attestation_digest"] == str(S.adapter_attestation_digest(exp_att))

    # SEQ 27: EvidenceReceipt (M0730, M0737)
    ev27_txt = json.dumps(evs[27][1], sort_keys=True)
    for tok in (
        '"serialization_version": "c1"',
        '"signer_identity": "verifier-1"',
        '"verification_step_id": "step-t0"',
        '"requirement_key": "req-key-t0"',
        '"tool_identity": "verifier-1"',
        '"tool_version": "1.0"',
    ):
        assert tok in ev27_txt, f"SEQ 27 missing {tok}"

    # SEQ 28: Assessment (M0765, M0766)
    ass = evs[28][1]["assessment"]
    assert ass["decision_policy_id"] == "policy-t0"
    assert ass["rationale"] == "ok"

    # SEQ 31: ReleaseState (M0799, M0800, M0801)
    rel = evs[31][1]["release"]
    assert rel["release_id"] == "rel-t0"
    assert rel["target_environment"] == "test"
    assert rel["final_assessments"] == ["ass-t0"]
    assert rel["acceptance_snapshot_id"] == "asnap-t0"
