"""Behavioural survivor-kill tests for Block 7 Fix Order 3 (SD-10..SD-13)."""
from __future__ import annotations

from dataclasses import replace
import json
import pathlib
import shutil
import sys
from types import SimpleNamespace

import pytest

from sclass.config.canonical import sha256_prefixed
from sclass.knowledge.digest import compute_manifest_signing_bytes
from sclass.knowledge.manifest import load_pack_manifest
from sclass.knowledge.migration import (
    PHASE_ORDER,
    PackMigrationError,
    project_pack_migration,
    project_revocation_invalidation,
)
from sclass.knowledge.pinning import pinnable_digests
from sclass.knowledge.playbook import StackPackCheckResult
from sclass.knowledge.provenance import verify_pack_provenance_and_license
from sclass.knowledge.verify import verify_and_resolve_pack
from sclass.lifecycle.knowledge_gates import (
    KNOWN_CHECK_IDS,
    produce_pd_ch6_013_stack_pack_adapters,
    produce_pd_ch6_014_oss_qualification_record,
)
from sclass.lifecycle.run import (
    _extract_session_ref_from_open,
    _is_mcp_batch_ok,
    drive_stdio_mcp_script,
    run_t0_product_flow,
)
from sclass.lifecycle.t0_authority import validate_t0_authority_bundle
from tests.block6.test_6e_t0_vertical_slice import _write_rehearsal_bundle
from tests.helpers.block7_packs import generate_rehearsal_publisher, write_signed_rehearsal_pack
from tests.helpers.qualification_helpers import test_only_registry_authority

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]


class _CustomAnchors:
    """Minimal non-Mapping object implementing .items() for migration.py branch coverage."""

    def __init__(self, data: dict[str, object]) -> None:
        self._data = data

    def items(self):
        return self._data.items()

    def keys(self):
        return self._data.keys()

    def __getitem__(self, key: str):
        return self._data[key]


def test_fo3_kills_migration_all_branches() -> None:
    d_old = "sha256:" + "a" * 64
    d_new = "sha256:" + "b" * 64
    d_other = "sha256:" + "c" * 64

    # M0002: exact PHASE_ORDER P0..P11
    assert PHASE_ORDER == tuple(f"P{i}" for i in range(12))
    assert "P12" not in PHASE_ORDER

    # M0008, M0009, M0078, M0088: uppercase & malformed digests raise with exact field names
    with pytest.raises(PackMigrationError, match="old_digest must be a non-zero lowercase sha256 digest"):
        project_pack_migration(old_digest="sha256:" + "A" * 64, new_digest=d_new, step_packs=[])
    with pytest.raises(PackMigrationError, match="new_digest must be a non-zero lowercase sha256 digest"):
        project_pack_migration(old_digest=d_old, new_digest="bad-new", step_packs=[])
    with pytest.raises(PackMigrationError, match="revoked_digest must be a non-zero lowercase sha256 digest"):
        project_revocation_invalidation(revoked_digest="bad-rev", step_packs=[])

    # M0010, M0016..M0021: Mapping with anchors fallback vs explicit pinned_skill_digests
    entries = [
        {"task_ref": "T-map-anchor", "phase": "P4", "anchors": {"selected_skill_pack_digests": [d_old]}},
        {"task_ref": "T-map-explicit", "phase": "P1", "pinned_skill_digests": [d_other], "anchors": {"selected_skill_pack_digests": [d_old]}},
        {"task_ref": "T-map-empty", "phase": "P0", "pinned_skill_digests": None},
        # M0022..M0035: object with Mapping anchors (both None and non-None task_ref/phase)
        SimpleNamespace(task_ref=None, phase=None, anchors={"task_ref": "T-obj-map-fb", "phase": "P2", "selected_skill_pack_digests": [d_old]}),
        SimpleNamespace(task_ref="T-obj-map-own", phase="P9", anchors={"task_ref": "T-wrong", "phase": "P0", "selected_skill_pack_digests": [d_old]}),
        # M0036..M0047: object with non-Mapping .items() anchors (both None and non-None task_ref/phase)
        SimpleNamespace(task_ref=None, phase=None, anchors=_CustomAnchors({"task_ref": "T-obj-items-fb", "phase": "P5", "selected_skill_pack_digests": [d_old]})),
        SimpleNamespace(task_ref="T-obj-items-own", phase="P8", anchors=_CustomAnchors({"task_ref": "T-wrong2", "phase": "P0", "selected_skill_pack_digests": [d_old]})),
        # Non-matching anchors object without items() -> pinned is None -> returns ()
        SimpleNamespace(task_ref="T-obj-noitems", phase="P0", anchors=object()),
        # Later entry with higher rank to kill M0072 (earliest_rank is None or rank < earliest_rank -> if True)
        {"task_ref": "T-late", "phase": "P11", "pinned_skill_digests": [d_old]},
    ]
    proj = project_pack_migration(old_digest=d_old, new_digest=d_new, step_packs=entries)
    assert proj == {
        "old_digest": d_old,
        "new_digest": d_new,
        "affected_tasks": [
            "T-late",
            "T-map-anchor",
            "T-obj-items-fb",
            "T-obj-items-own",
            "T-obj-map-fb",
            "T-obj-map-own",
        ],
        "replay_point": "P2",
        "requires_approval": True,
    }

    # M0049, M0050, M0053: invalid task_ref (non-str & whitespace)
    with pytest.raises(PackMigrationError, match="step_pack missing valid task_ref"):
        project_pack_migration(old_digest=d_old, new_digest=d_new, step_packs=[{"task_ref": 123, "phase": "P0", "pinned_skill_digests": [d_old]}])
    with pytest.raises(PackMigrationError, match="step_pack missing valid task_ref"):
        project_pack_migration(old_digest=d_old, new_digest=d_new, step_packs=[{"task_ref": "   ", "phase": "P0", "pinned_skill_digests": [d_old]}])

    # M0065, M0067: invalid pinned_skill_digests type
    with pytest.raises(PackMigrationError, match="must be a sequence"):
        project_pack_migration(old_digest=d_old, new_digest=d_new, step_packs=[{"task_ref": "T1", "phase": "P0", "pinned_skill_digests": "not-a-seq"}])


def test_fo3_kills_pinning_all_branches(tmp_path: pathlib.Path) -> None:
    priv, tp = generate_rehearsal_publisher(tmp_path / "keys")
    signed_dir = tmp_path / "signed"
    write_signed_rehearsal_pack(signed_dir, private_key=priv, publisher_key_ref="rehearsal-pub-1")
    v_ok = verify_and_resolve_pack(
        signed_dir, workspace_root=tmp_path, trusted_publishers_path=tp, known_check_ids=KNOWN_CHECK_IDS
    )
    assert pinnable_digests(v_ok) == (v_ok.pack.computed_content_digest,)

    # M0010, M0011, M0013: revoked alone, decision_log.valid=False alone
    assert pinnable_digests(replace(v_ok, revoked=True)) == ()
    assert pinnable_digests(replace(v_ok, decision_log=replace(v_ok.decision_log, valid=False))) == ()

    # M0015, M0016, M0020: each pack flag individually False
    assert pinnable_digests(replace(v_ok, pack=replace(v_ok.pack, errors=("schema_err",)))) == ()
    assert pinnable_digests(replace(v_ok, pack=replace(v_ok.pack, content_digest_matches=False))) == ()
    assert pinnable_digests(replace(v_ok, pack=replace(v_ok.pack, evidence_digest_matches=False))) == ()

    # M0022, M0023, M0026, M0027: non-str, uppercase, zero digest
    assert pinnable_digests(replace(v_ok, pack=replace(v_ok.pack, computed_content_digest=123))) == ()  # type: ignore[arg-type]
    assert pinnable_digests(replace(v_ok, pack=replace(v_ok.pack, computed_content_digest="sha256:" + "A" * 64))) == ()
    assert pinnable_digests(replace(v_ok, pack=replace(v_ok.pack, computed_content_digest="sha256:" + "0" * 64))) == ()

    # M0030: RESOLVED requires trusted=True AND not quarantined
    assert pinnable_digests(replace(v_ok, trusted=False)) == ()
    assert pinnable_digests(replace(v_ok, lint=replace(v_ok.lint, quarantined=True))) == ()


def test_fo3_kills_provenance_all_branches(tmp_path: pathlib.Path) -> None:
    base = _REPO_ROOT / "packs" / "python-backend"
    valid_dig = sha256_prefixed(b"valid-third-party")

    def run_case(name: str, mut):
        pd = tmp_path / name
        shutil.copytree(base, pd)
        sp = pd / "provenance" / "source.json"
        doc = json.loads(sp.read_text(encoding="utf-8"))
        mut(pd, doc)
        sp.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return verify_pack_provenance_and_license(load_pack_manifest(pd))

    # Valid third-party entry passes (kills M0080, M0061, M0070, M0086)
    ok_tp = run_case("tp_ok", lambda _pd, d: d.__setitem__("third_party_material", [{"source_url": "https://example.invalid/ok", "spdx": "MIT", "sha256": valid_dig}]))
    assert ok_tp.provenance_verified is True
    assert ok_tp.license_verified is True

    # Missing third_party_material (M0043..M0048)
    o_miss_tp = run_case("tp_miss", lambda _pd, d: d.pop("third_party_material", None))
    assert o_miss_tp.provenance_verified is False
    assert o_miss_tp.license_verified is True
    assert "provenance_third_party_material_missing:provenance/source.json" in o_miss_tp.reasons

    # Non-mapping item in third_party_material (M0052..M0057)
    o_nonmap = run_case("tp_nonmap", lambda _pd, d: d.__setitem__("third_party_material", ["bad"]))
    assert o_nonmap.provenance_verified is False
    assert "third_party_material_invalid:provenance/source.json[0]" in o_nonmap.reasons

    # Invalid source_url (non-str & whitespace) (M0058, M0061..M0069)
    for tag, bad_url in (("url_int", 99), ("url_ws", "   ")):
        o_url = run_case(tag, lambda _pd, d, u=bad_url: d.__setitem__("third_party_material", [{"source_url": u, "spdx": "MIT", "sha256": valid_dig}]))
        assert o_url.provenance_verified is False
        assert "third_party_material_invalid:provenance/source.json[0]:source_url" in o_url.reasons

    # Invalid/missing spdx (non-str & whitespace) (M0059, M0070..M0079)
    for tag, bad_spdx in (("spdx_int", 99), ("spdx_ws", "   ")):
        o_spdx = run_case(tag, lambda _pd, d, s=bad_spdx: d.__setitem__("third_party_material", [{"source_url": "https://example.invalid/x", "spdx": s, "sha256": valid_dig}]))
        assert o_spdx.provenance_verified is False
        assert o_spdx.license_verified is False
        assert "third_party_license_not_allowed:provenance/source.json[0]:missing" in o_spdx.reasons

    # Uppercase/malformed third-party sha256 (M0060, M0086..M0092)
    o_dig = run_case("tp_upper", lambda _pd, d: d.__setitem__("third_party_material", [{"source_url": "https://example.invalid/x", "spdx": "MIT", "sha256": "sha256:" + "A" * 64}]))
    assert o_dig.provenance_verified is False
    assert "third_party_material_invalid:provenance/source.json[0]:sha256" in o_dig.reasons

    # transformation_digest missing / invalid / uppercase / mismatch (M0183..M0201)
    o_td_miss = run_case("td_miss", lambda _pd, d: d.pop("transformation_digest", None))
    assert o_td_miss.provenance_verified is False
    assert "provenance_transformation_digest_missing:provenance/source.json" in o_td_miss.reasons

    o_td_upper = run_case("td_upper", lambda _pd, d: d.__setitem__("transformation_digest", "sha256:" + "A" * 64))
    assert o_td_upper.provenance_verified is False
    assert "provenance_transformation_digest_invalid:provenance/source.json" in o_td_upper.reasons

    o_td_bad = run_case("td_bad", lambda _pd, d: d.__setitem__("transformation_digest", "sha256:" + "f" * 64))
    assert o_td_bad.provenance_verified is False
    assert "provenance_transformation_digest_mismatch:provenance/source.json" in o_td_bad.reasons

    # Missing content/ directory triggers ValueError in both transformation and coverage checks (M0135, M0227)
    o_nocontent = run_case("no_content", lambda pd, _d: shutil.rmtree(pd / "content"))
    assert o_nocontent.provenance_verified is False
    expected_missing_content = f"provenance_incomplete:pack content directory missing: {tmp_path / 'no_content' / 'content'}"
    assert o_nocontent.reasons.count(expected_missing_content) == 2


def test_fo3_kills_knowledge_gates_migration_revocation_edges() -> None:
    auth = test_only_registry_authority()
    d_old = "sha256:" + "a" * 64
    d_new = "sha256:" + "b" * 64
    stack_res = StackPackCheckResult(
        declared_families=("unit",),
        qualified_families=(),
        blocked_families=("unit",),
        unblocked_unqualified_families=(),
        explicitly_blocks_applicable_checks=True,
        stack_pack={},
        valid=True,
        reasons=(),
    )
    # M0097: malformed revoked_digest must not raise PackMigrationError
    _o13_bad, r13_bad = produce_pd_ch6_013_stack_pack_adapters(
        stack_res, revoked_digest="not-a-digest", step_packs=[], authority=auth
    )
    assert r13_bad["reasons"] == []
    # M0100: valid revoked_digest with no affected tasks adds no invalidation reason
    _o13_none, r13_none = produce_pd_ch6_013_stack_pack_adapters(
        stack_res, revoked_digest=d_old, step_packs=[], authority=auth
    )
    assert r13_none["reasons"] == []
    # M0128: only migration_old_digest provided -> no migration reason
    _o14_half, r14_half = produce_pd_ch6_014_oss_qualification_record(
        {}, migration_old_digest=d_old, migration_new_digest=None, step_packs=[], authority=auth
    )
    assert r14_half["reasons"] == []
    # M0134: both provided with empty step_packs -> exact replay_point NONE
    _o14_none, r14_none = produce_pd_ch6_014_oss_qualification_record(
        {}, migration_old_digest=d_old, migration_new_digest=d_new, step_packs=[], authority=auth
    )
    assert "migration_requires_approval:NONE" in r14_none["reasons"]


def test_fo3_kills_run_mcp_helpers_and_echo_defaults(tmp_path: pathlib.Path) -> None:
    # _extract_session_ref_from_open boundaries (M0157..M0183)
    assert _extract_session_ref_from_open(None) == ""
    assert _extract_session_ref_from_open({"result": "not-map"}) == ""
    assert _extract_session_ref_from_open({"result": {"resource_refs": "not-list"}}) == ""
    assert _extract_session_ref_from_open({"result": {"resource_refs": [123, "sclass://other/a", "sclass://session/"]}}) == ""
    assert _extract_session_ref_from_open({"result": {"resource_refs": ["sclass://session/", "sclass://session/real"]}}) == "real"
    assert _extract_session_ref_from_open({"result": {"resource_refs": ["sclass://session/x"]}}) == "x"

    # _is_mcp_batch_ok strict rejections (M0186..M0240)
    ok_batch = [
        {"id": 1, "result": {"result": "OK", "error": None, "resource_refs": ["sclass://session/s-1"]}},
        {"id": 2, "result": {"result": "OK", "error": None, "resource_refs": []}},
        {"id": 3, "result": {"result": "OK", "error": None, "resource_refs": []}},
        {"id": 4, "result": {"result": "OK", "error": None, "resource_refs": []}},
    ]
    assert _is_mcp_batch_ok(ok_batch) is True
    assert _is_mcp_batch_ok("1234") is False
    assert _is_mcp_batch_ok(b"1234") is False
    assert _is_mcp_batch_ok(None) is False  # type: ignore[arg-type]
    assert _is_mcp_batch_ok(["bad", *ok_batch[1:]]) is False
    assert _is_mcp_batch_ok([{"id": 1, "error": None, "result": ok_batch[0]["result"]}, *ok_batch[1:]]) is False
    assert _is_mcp_batch_ok([ok_batch[0], {"id": 2, "result": "bad"}, *ok_batch[2:]]) is False
    assert _is_mcp_batch_ok([ok_batch[0], {"id": 2, "result": {"result": "OK", "error": "boom"}}, *ok_batch[2:]]) is False
    assert _is_mcp_batch_ok([ok_batch[0], {"id": 2, "result": {"result": "OK", "error": None, "msg": "INVALID_REQUEST"}}, *ok_batch[2:]]) is False
    assert _is_mcp_batch_ok([ok_batch[0], {"id": 2, "result": {"result": "REJECTED", "error": None}}, *ok_batch[2:]]) is False
    assert _is_mcp_batch_ok([ok_batch[0], {"id": 2, "result": {"result": "NOT_FOUND", "error": None}}, *ok_batch[2:]]) is False

    # Echo server verifying all defaults ("UNAVAILABLE", request_id, pending-open, page_size=50) (M0292..M0339)
    log_path = tmp_path / "echo_log.jsonl"
    pkg = tmp_path / "sclass" / "mcp"
    pkg.mkdir(parents=True)
    (tmp_path / "sclass" / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "__main__.py").write_text(
        "import json, sys\n"
        f"log = open({str(log_path)!r}, 'w', encoding='utf-8')\n"
        "for line in sys.stdin:\n"
        "    req = json.loads(line)\n"
        "    log.write(json.dumps(req, sort_keys=True) + '\\n')\n"
        "    sys.stdout.write(json.dumps({'jsonrpc': '2.0', 'id': req['id'], 'result': {}}) + '\\n')\n"
        "    sys.stdout.flush()\n"
        "log.close()\n",
        encoding="utf-8",
    )
    wrapper = tmp_path / "py_wrap.sh"
    wrapper.write_text(f"#!/bin/sh\nPYTHONPATH={str(tmp_path)!r} exec {sys.executable} \"$@\"\n", encoding="utf-8")
    wrapper.chmod(0o755)
    drive_stdio_mcp_script(workspace_root=tmp_path, db_path=tmp_path / "d.sqlite", workspace_id="ws-def", python_exe=str(wrapper))
    reqs = [json.loads(ln) for ln in log_path.read_text(encoding="utf-8").splitlines()]
    assert reqs[0]["params"]["request_id"] == "ws-def-req-1"
    assert reqs[0]["params"]["payload"]["target_snapshot_ref"] == "UNAVAILABLE"
    assert reqs[1]["params"]["request_id"] == "ws-def-req-2"
    assert reqs[1]["params"]["session_binding_ref"] == "pending-open"
    assert reqs[1]["params"]["payload"]["last_gate_digest"] == "UNAVAILABLE"
    assert reqs[2]["params"]["request_id"] == "ws-def-req-3"
    assert reqs[2]["params"]["payload"]["scope_digest"] == "UNAVAILABLE"
    assert reqs[2]["params"]["payload"]["test_input_set_digest"] == "UNAVAILABLE"
    assert reqs[3]["params"]["request_id"] == "ws-def-req-4"
    assert reqs[3]["params"]["payload"]["page_size"] == 50


def test_fo3_kills_run_signed_rehearsal_pack_pins_steppack(tmp_path: pathlib.Path) -> None:
    """Real T0 flow with a signed rehearsal pack pins its content digest into P0 StepPack (kills M0968..M0971)."""
    ws = tmp_path / "ws"
    ws.mkdir()
    priv, tp = generate_rehearsal_publisher(tmp_path / "keys")
    packs_root = tmp_path / "packs"
    pd = packs_root / "python-backend"
    shutil.copytree(_REPO_ROOT / "packs" / "python-backend", pd)
    (pd / "PACK-SIGNATURE-PENDING.md").unlink(missing_ok=True)
    m = json.loads((pd / "pack.json").read_text(encoding="utf-8"))
    m.pop("signature", None)
    m["publisher_key_ref"] = "rehearsal-pub-1"
    m["signature"] = "ed25519:" + priv.sign(compute_manifest_signing_bytes(m)).hex()
    (pd / "pack.json").write_text(json.dumps(m, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    shutil.copytree(_REPO_ROOT / "packs" / "python-backend", ws / "packs" / "python-backend")

    bp = _write_rehearsal_bundle(tmp_path / "auth", authority_mode="REHEARSAL")
    auth = validate_t0_authority_bundle(bp, expected_mode="REHEARSAL")
    res = run_t0_product_flow(
        workspace_root=ws,
        db_path=tmp_path / "t0.sqlite",
        evidence_dir=ws / ".sclass" / "evidence",
        bundle_path=ws / ".sclass" / "t0_audit_bundle.json",
        workspace_id="ws-fo3-signed",
        authority=auth,
        packs_root=packs_root,
        trusted_publishers_path=tp,
        registry_authority=test_only_registry_authority(),
    )
    assert res.mcp_responses_ok is True
    bundle = json.loads((ws / ".sclass" / "t0_audit_bundle.json").read_text(encoding="utf-8"))
    g012 = [g for g in bundle["gates"] if g["must_id"] == "PD-CH6-012"]
    assert len(g012) == 1
    assert g012[0]["inputs"]["in_flight"] is True
    assert g012[0]["inputs"]["content_digest_pinned"] is True
    assert g012[0]["inputs"]["compiler_digest_pinned"] is True
    assert g012[0]["inputs"]["_sources"]["source_ref"] == "steppacks:1"
