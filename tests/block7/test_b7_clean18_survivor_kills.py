"""Behavioural killer tests for Run 1 clean-18 survivors (L14, zero kernel mocks, L1)."""
from __future__ import annotations

import pathlib
import shutil

from sclass.config.canonical import sha256_prefixed
from sclass.knowledge.digest import compute_manifest_signing_bytes, compute_pack_evidence_digest
from sclass.knowledge.verify import verify_and_resolve_pack
from sclass.lifecycle.knowledge_gates import KNOWN_CHECK_IDS
from sclass.product.gate_evaluator import _classify_kernel_value, evaluate_f5_gate
from sclass.product.registry import GateState, evaluate
from sclass_semantics_v6_0_1 import AuthorizationState
from tests.helpers.block7_packs import generate_rehearsal_publisher
from tests.helpers.qualification_helpers import test_only_registry_authority

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]


def _signed_pack(tmp_path: pathlib.Path, name: str):
    import json
    priv, tp = generate_rehearsal_publisher(tmp_path / f"k_{name}")
    pd = tmp_path / name
    shutil.copytree(_REPO_ROOT / "packs" / "python-backend", pd)
    (pd / "PACK-SIGNATURE-PENDING.md").unlink(missing_ok=True)
    m = json.loads((pd / "pack.json").read_text(encoding="utf-8"))
    m.pop("signature", None)
    m["publisher_key_ref"] = "rehearsal-pub-1"
    m["evidence_digest"] = compute_pack_evidence_digest(pd)
    m["signature"] = "ed25519:" + priv.sign(compute_manifest_signing_bytes(m)).hex()
    (pd / "pack.json").write_text(json.dumps(m, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return pd, tp, m


def test_kill_lifecycle_p6_and_p5_validation_survivors() -> None:
    auth = test_only_registry_authority()

    # PD-CH2-038 (lifecycle_p6.py L98-99)
    bad_scope = evaluate(
        "PD-CH2-038",
        {"declared_scope": ["a.py", " "], "delta_files": ["a.py"]},
        authority=auth,
    )
    assert bad_scope.state == GateState.MISSING
    bad_delta = evaluate(
        "PD-CH2-038",
        {"declared_scope": ["a.py"], "delta_files": ["a.py", ""]},
        authority=auth,
    )
    assert bad_delta.state == GateState.MISSING

    # PD-F7-006 (lifecycle_p6.py L145-152)
    for ev in (
        {"claimed_symbols": ["foo"], "post_delta_symbols": "not-a-collection"},
        {"claimed_symbols": ["foo", " "], "post_delta_symbols": ["foo"]},
        {"claimed_symbols": ["foo"], "post_delta_symbols": ["foo", " "]},
        {"claimed_symbols": ["foo"], "post_delta_symbols": [123]},
    ):
        out = evaluate("PD-F7-006", ev, authority=auth)
        assert out.state == GateState.MISSING
        assert out.detail != ""

    # PD-CH2-033 (lifecycle_p5.py L52-55)
    for td, id_ in ((-1, 1), (0, -1)):
        out = evaluate("PD-CH2-033", {"test_delta_seq": td, "impl_delta_seq": id_}, authority=auth)
        assert out.state == GateState.MISSING
        assert out.detail != ""

    # PD-CH2-046 (lifecycle_p5.py L278)
    for mapping in ({"": "d"}, {"k": " "}, {1: "d"}, {"k": 2}):
        out = evaluate(
            "PD-CH2-046",
            {
                "primary_test_digest": "sha256:" + "1" * 64,
                "bound_test_input_set": mapping,
                "candidate_result": {"test_input_digest": "sha256:" + "1" * 64, "passed": True},
            },
            authority=auth,
        )
        assert out.state == GateState.MISSING

    # PD-CH2-047 (lifecycle_p5.py L327-349)
    for bad_tuple in ("not-seq", ["only-one"], ["", "reason"], ["id", " "], [1, "r"], ["id", 2]):
        out = evaluate(
            "PD-CH2-047",
            {
                "designed_test_tuple": bad_tuple,
                "adapter_structured_result": {"failed_test": "id", "failure_reason": "reason"},
            },
            authority=auth,
        )
        assert out.state == GateState.MISSING
    for bad_res in (
        {"failed_test": "", "failure_reason": "reason"},
        {"failed_test": "id", "failure_reason": " "},
        {"failed_test": 1, "failure_reason": "reason"},
        {"failed_test": "id", "failure_reason": 2},
    ):
        out = evaluate(
            "PD-CH2-047",
            {"designed_test_tuple": ("id", "reason"), "adapter_structured_result": bad_res},
            authority=auth,
        )
        assert out.state == GateState.MISSING


def test_kill_lifecycle_p11_survivors() -> None:
    auth = test_only_registry_authority()
    good_dig = sha256_prefixed(b"signal")

    # PD-CH2-054: both allowed actions pass; bad digest returns exact failure token
    for act in ("propose_p0_reentry", "p0_reentry"):
        ok = evaluate(
            "PD-CH2-054",
            {
                "source_event_ref": "evt-1",
                "digest_binding": good_dig,
                "proposed_action": act,
            },
            authority=auth,
        )
        assert ok.state == GateState.SATISFIED
    bad_d = evaluate(
        "PD-CH2-054",
        {"source_event_ref": "evt-1", "digest_binding": "not-a-digest", "proposed_action": "p0_reentry"},
        authority=auth,
    )
    assert bad_d.state == GateState.MISSING
    assert bad_d.failures == ["MISSING[PD-CH2-054]"]

    # PD-CH2-063: missing/non-bool treated_as_complete returns exact failure token
    bad_t = evaluate(
        "PD-CH2-063",
        {
            "questions_asked": 5,
            "question_budget": 3,
            "open_blockers": ["b1"],
            "treated_as_complete": "yes",
        },
        authority=auth,
    )
    assert bad_t.state == GateState.MISSING
    assert bad_t.failures == ["MISSING[PD-CH2-063]"]


def test_kill_gate_evaluator_survivors() -> None:
    # _classify_kernel_value exact enum checks
    assert _classify_kernel_value(AuthorizationState.ALLOW) == "ALLOW"
    assert _classify_kernel_value(AuthorizationState.DENY) == "DENY"
    assert _classify_kernel_value(None) is None
    assert _classify_kernel_value("ALLOW") == "ALLOW"
    assert _classify_kernel_value("DENY") == "DENY"
    assert _classify_kernel_value("MAYBE") is None
    assert _classify_kernel_value(123) is None

    # R34-01 PD-F5-004 exact fields on zero/blank/empty relevant_input_digests
    from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY
    base_kw = dict(
        phase="P5",
        canonical_state_binding={"workspace_snapshot_id": "snap-1"},
        pinned_guidance={"pack": "p1"},
        policy_version="6.0.1",
        evaluator_version="1.0",
        evaluation_instant="2026-12-30T00:00:00Z",
        checks=[{"check_id": "c1", "status": "SATISFIED", "input_digest": "sha256:" + "1" * 64}],
        skill_added_checks=[],
        kernel_execution_gate="ALLOW",
        caller_authority=QUALIFIED_EVALUATOR_BOUNDARY,
    )
    for bad_rel in ([], [""], ["0"], ["sha256:0"], ["sha256:" + "0" * 64]):
        res = evaluate_f5_gate(relevant_input_digests=bad_rel, require_relevant_input_digests=True, **base_kw)
        assert res.product_gate.state == GateState.MISSING
        assert res.product_gate.failures == ["PD-F5-004"]
        assert res.combined == "MISSING[PD-F5-004]"
        assert res.action_result == "BLOCKED"
        assert res.product_gate.explain["failure_entries"][0]["check_id"] == "RELEVANT_INPUT_DIGESTS_REQUIRED"
        assert res.product_gate.explain["failure_entries"][0]["inputs_digest"] == "MISSING_OR_ZERO"
        assert res.explain == {"blocked": []}

    # BLOCKED_ON_HUMAN vs BLOCKED check status
    for st in ("BLOCKED_ON_HUMAN", "BLOCKED"):
        res_b = evaluate_f5_gate(
            phase="P5",
            canonical_state_binding={"workspace_snapshot_id": "snap-1"},
            pinned_guidance={"pack": "p1"},
            policy_version="6.0.1",
            evaluator_version="1.0",
            evaluation_instant="2026-12-30T00:00:00Z",
            relevant_input_digests=["sha256:" + "1" * 64],
            checks=[{"check_id": "chk-b", "status": st, "input_digest": "sha256:" + "2" * 64}],
            skill_added_checks=[],
            kernel_execution_gate="ALLOW",
            caller_authority=QUALIFIED_EVALUATOR_BOUNDARY,
        )
        assert res_b.product_gate.state == GateState.BLOCKED_ON_HUMAN
        assert res_b.combined.startswith("BLOCKED_ON_HUMAN[")
        assert res_b.action_result == "BLOCKED"
        assert res_b.explain["blocked"] == ["chk-b"]

    # Missing failure check returns MISSING[PD-F5-003] and populates failure_entries
    res_m = evaluate_f5_gate(
        phase="P5",
        canonical_state_binding={"workspace_snapshot_id": "snap-1"},
        pinned_guidance={"pack": "p1"},
        policy_version="6.0.1",
        evaluator_version="1.0",
        evaluation_instant="2026-12-30T00:00:00Z",
        relevant_input_digests=["sha256:" + "1" * 64],
        checks=[{"check_id": "chk-m", "status": "MISSING", "input_digest": "sha256:" + "2" * 64}],
        skill_added_checks=[],
        kernel_execution_gate="ALLOW",
        caller_authority=QUALIFIED_EVALUATOR_BOUNDARY,
    )
    assert res_m.product_gate.state == GateState.MISSING
    assert res_m.combined.startswith("MISSING[")
    assert res_m.action_result == "BLOCKED"
    assert res_m.explain["failure_entries"][0]["check_id"] == "chk-m"


def test_kill_verify_py_exact_reason_and_status_survivors(tmp_path: pathlib.Path) -> None:
    import json
    pd, tp, m = _signed_pack(tmp_path, "vp")

    # 1. Non-empty unknown check -> QUARANTINED (not INVALID)
    pd_chk = tmp_path / "vp_chk"
    shutil.copytree(pd, pd_chk)
    m_chk = dict(m)
    m_chk["check_refs"] = ["NOT_A_REAL_CHECK"]
    m_chk.pop("signature", None)
    priv, tp_chk = generate_rehearsal_publisher(tmp_path / "k_chk")
    m_chk["signature"] = "ed25519:" + priv.sign(compute_manifest_signing_bytes(m_chk)).hex()
    (pd_chk / "pack.json").write_text(json.dumps(m_chk, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    v_chk = verify_and_resolve_pack(pd_chk, workspace_root=tmp_path, trusted_publishers_path=tp_chk, known_check_ids=KNOWN_CHECK_IDS)
    assert v_chk.resolution_status == "QUARANTINED"
    assert v_chk.trusted is False
    assert v_chk.skill_digests and v_chk.pack_digests

    # 2. Tampered content_digest (with valid schema & evidence_digest) -> INVALID with empty pins
    pd_cd = tmp_path / "vp_cd"
    shutil.copytree(pd, pd_cd)
    (pd_cd / "content" / "checks.json").write_bytes((pd_cd / "content" / "checks.json").read_bytes() + b" ")
    v_cd = verify_and_resolve_pack(pd_cd, workspace_root=tmp_path, trusted_publishers_path=tp, known_check_ids=KNOWN_CHECK_IDS)
    assert v_cd.resolution_status == "INVALID"
    assert v_cd.skill_digests == () and v_cd.pack_digests == ()

    # 3. Missing LICENSE with valid signature & digests -> INVALID with empty pins
    pd_lic = tmp_path / "vp_lic"
    shutil.copytree(pd, pd_lic)
    (pd_lic / "LICENSE").unlink()
    v_lic = verify_and_resolve_pack(pd_lic, workspace_root=tmp_path, trusted_publishers_path=tp, known_check_ids=KNOWN_CHECK_IDS)
    assert v_lic.resolution_status == "INVALID"
    assert v_lic.skill_digests == () and v_lic.pack_digests == ()

    # 4. Unsigned pack with clean provenance/licence -> UNSIGNED_CANDIDATE with pins
    pd_un = tmp_path / "vp_un"
    shutil.copytree(_REPO_ROOT / "packs" / "python-backend", pd_un)
    v_un = verify_and_resolve_pack(pd_un, workspace_root=tmp_path, known_check_ids=KNOWN_CHECK_IDS)
    assert v_un.resolution_status == "UNSIGNED_CANDIDATE"
    assert v_un.trusted is False
    assert "signature_missing" in v_un.reasons
    assert v_un.skill_digests and v_un.pack_digests

    # 5. Missing supported_stack_ids fallback
    pd_ns = tmp_path / "vp_ns"
    shutil.copytree(pd, pd_ns)
    m_ns = dict(m)
    m_ns.pop("supported_stack_ids", None)
    m_ns.pop("signature", None)
    priv_ns, tp_ns = generate_rehearsal_publisher(tmp_path / "k_ns")
    m_ns["signature"] = "ed25519:" + priv_ns.sign(compute_manifest_signing_bytes(m_ns)).hex()
    (pd_ns / "pack.json").write_text(json.dumps(m_ns, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    v_ns = verify_and_resolve_pack(pd_ns, workspace_root=tmp_path, trusted_publishers_path=tp_ns, known_check_ids=KNOWN_CHECK_IDS)
    assert v_ns.resolution_status == "RESOLVED"
    assert v_ns.trusted is True
