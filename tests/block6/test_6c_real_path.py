"""PR 6c real-path closure: real repo -> P0->P4 via public ControlPlane API -> audit export -> replay equal."""
from __future__ import annotations

import pathlib

import sclass_semantics_v6_0_1 as S
from sclass.guidance.provenance import resolve_state_binding_provenance
from sclass.lifecycle.collectors.authorization import submit_authorization
from sclass.lifecycle.collectors.digests import digest_canonical_json, scan_emitted_digests
from sclass.lifecycle.phases.base import collect_python_symbols
from sclass.lifecycle.phases.p0 import run_p0
from sclass.lifecycle.phases.p1 import run_p1
from sclass.lifecycle.phases.p2 import run_p2
from sclass.lifecycle.phases.p3 import run_p3
from sclass.lifecycle.phases.p4 import run_p4
from sclass.lifecycle.steppacks_b6 import build_phase_step_pack
from sclass.product.audit_export import export_audit_bundle, open_bundle_readonly
from sclass.product.gate import GateState
from sclass.product.claim_ledger import (
    InMemoryCanonicalDependencyResolver,
    InMemoryKernelEvidenceResolver,
    InMemoryObligationClosureResolver,
    InMemoryRepositoryIntelligenceIndex,
)
from tests.block6.test_6a_authorization import _build_dec, _setup_auth_env
from tests.helpers.qualification_helpers import (
    test_adapter_ref_for as _adapter_ref,
    test_only_qualified_registry,
    test_only_registry_authority,
)


def test_6c_real_path_p0_to_p4_export_and_replay(tmp_path: pathlib.Path) -> None:
    ring, store, cp, ws, bundle, _pol, snap = _setup_auth_env(tmp_path)
    try:
        wt = tmp_path / "repo"
        (wt / "pkg").mkdir(parents=True, exist_ok=True)
        (wt / "pkg" / "mod.py").write_text(
            "CONST = 1\ndef helper_fn():\n    return CONST\nclass Svc:\n    pass\n",
            encoding="utf-8",
        )
        # Real stdlib AST symbol extraction
        syms = collect_python_symbols(wt)
        assert {"CONST", "helper_fn", "Svc"}.issubset(syms)
        syms_rel = collect_python_symbols(wt, rel_paths=["pkg/mod.py", "missing.py", "README.md"])
        assert syms_rel == {"CONST", "helper_fn", "Svc"}

        snap_dig = str(S.target_snapshot_digest(snap))
        skill_dig = digest_canonical_json({"skill": "python-v1", "version": "1.0"})
        auth = test_only_registry_authority()

        r_p0 = run_p0(
            workspace_id=ws, work_type="FEATURE", lane="STANDARD",
            risk_tier="LOW", target_snapshot_digest=snap_dig,
            human_gate_required=False,
        )
        assert r_p0.state is GateState.SATISFIED

        with test_only_qualified_registry():
            r_p1 = run_p1(
                discovery={
                    "target_snapshot_digest": snap_dig,
                    "index_coverage_ratio": 1.0,
                    "high_impact_unknowns_resolved": True,
                    "policy_floor_respected": True,
                },
                target_snapshot_resolved=True,
                skills_resolved=True,
                pinned_skill_digests=[skill_dig],
                target_snapshot_digest=snap_dig,
                policy_digest=snap_dig,
                evaluator_record_ref="rec-6c-rp",
                profile_digest=skill_dig,
                policy_floor_digest=snap_dig,
                f7_003_evidence={
                    "claim": {"claim_id": "CL-6C-1", "type": "behavioral", "subject": "helper_fn", "evidence_refs": ["EV-1"], "created_by_delta": False},
                    "evidence_resolver": InMemoryKernelEvidenceResolver(["EV-1"]),
                    "repo_index": InMemoryRepositoryIntelligenceIndex(pre_delta_symbols=sorted(syms), post_delta_overlay=sorted(syms)),
                    "dependency_resolver": InMemoryCanonicalDependencyResolver({"pkg": snap_dig}),
                    "obligation_resolver": InMemoryObligationClosureResolver(["OBL-1"]),
                    "dependency_resolution_checked": True,
                    "adapter_ref": _adapter_ref("PD-F7-003"),
                },
                f7_004_evidence={
                    "claim": {"claim_id": "CL-6C-2", "type": "reference", "subject": "helper_fn", "evidence_refs": [], "created_by_delta": False},
                    "evidence_resolver": InMemoryKernelEvidenceResolver(["EV-1"]),
                    "repo_index": InMemoryRepositoryIntelligenceIndex(pre_delta_symbols=sorted(syms), post_delta_overlay=sorted(syms)),
                    "dependency_resolver": InMemoryCanonicalDependencyResolver({"pkg": snap_dig}),
                    "obligation_resolver": InMemoryObligationClosureResolver(["OBL-1"]),
                    "pre_delta_symbol_checked": True,
                    "adapter_ref": _adapter_ref("PD-F7-004"),
                },
                f7_006_evidence={
                    "claimed_symbols": sorted(syms)[:1],
                    "created_by_delta": True,
                    "post_delta_symbols": sorted(syms),
                    "post_delta_claim_checked": True,
                    "adapter_ref": _adapter_ref("PD-F7-006"),
                },
                authority=auth,
            )
            assert r_p1.all_satisfied() is True

            r_p2 = run_p2(
                requirements=[{"id": "REQ-1", "text": "helper_fn returns CONST"}],
                f1_004_evidence={
                    "artifact": {"artifact_class": "data", "contract": {"schema": "v1"}, "positive": {"ok": 1}, "negative": {"ok": -1, "observed": "rejected"}},
                    "independent_verifier_result": "PASS",
                    "adapter_adequacy_verified": True,
                    "adapter_ref": _adapter_ref("PD-F1-004"),
                },
                question_budget_remaining=3,
                open_high_impact_questions=0,
                authority=auth,
            )
            assert r_p2.all_satisfied() is True

            r_p3 = run_p3(
                requirements=[{"id": "REQ-1", "semantic_coverage": True}],
                domain_entities=[{"name": "Svc", "invariants": ["const == 1"]}],
                architecture_elements=[{"name": "mod", "provenance": {"source_digest": snap_dig}}],
                material_dependencies=[{"source": "Svc", "destination": "helper_fn"}],
                represented_edges=[("Svc", "helper_fn")],
                domain_model={"entities": [{"name": "Svc", "attributes": ["id"], "invariants": ["const == 1"], "contracts": ["C1"]}]},
                architecture_record={"components": ["mod"], "interfaces": ["helper_fn"], "dependency_edges": [("Svc", "helper_fn")], "data_flows": [{"id": "f1", "source": "Svc", "destination": "helper_fn"}], "source_refs": ["REQ-1"]},
                invariants=[{"name": "i1", "fragment": "BOUNDED_ARITHMETIC", "supported": True}],
                constraints=[{"id": "c1", "relationship": "uses", "cardinality": "1:1"}],
                change_surface_boundaries=["Svc"],
                dependency_edges=[("Svc", "helper_fn")],
                data_flows=[{"id": "f1", "source": "Svc", "destination": "helper_fn", "contract": "C1", "transformation": "id"}],
                interfaces=[{"name": "helper_fn", "signature_type": "int", "domain_contract_type": "int", "requirement_predicate_type": "int"}],
                has_unknown_contradiction=False,
                adr_sources=[{"id": "ADR-1", "digest": snap_dig, "lint_passed": True, "is_stale": False}],
                must_ids=["PD-CH2-013", "PD-CH2-014"],
                authority=auth,
            )
            assert r_p3.all_satisfied() is True

            r_p4 = run_p4(
                lane_type="STANDARD",
                task_units=2,
                task_count=1,
                graph_edges={"n-1": []},
                tasks=[{"task_id": "n-1", "declared_write_set": ["pkg/mod.py"]}],
                authority=auth,
            )
            assert r_p4.all_satisfied() is True

        # Authorize work node via public ControlPlane API
        dec = _build_dec(ring, store, ws, nid="n-1", did="dec-6c-real")
        res = submit_authorization(cp, ws, command_id="c-auth-6c", actor_id="human-1", sign_command=bundle.sign_command, decision=dec)  # type: ignore[arg-type]
        assert res.disposition.value == "APPLIED"

        st_live = store._load_canonical_state(ws)
        prov = resolve_state_binding_provenance(st_live, execution_generation=1, governing_budget_lineage_id="lineage-1")
        assert prov.status == "SOURCED" and prov.reason_code == "OK"
        sp = build_phase_step_pack(phase="P4", task_ref="n-1", provenance=prov, pinned_skill_digests=(skill_dig,))
        assert sp.gate_output == "SATISFIED"

        gate_records = []
        for pr in (r_p1, r_p2, r_p3, r_p4):
            for mid, out in pr.gate_outputs:
                gate_records.append({"must_id": mid, "inputs": {"phase": pr.phase, "snapshot": snap_dig}, "output": out})
        assert len(gate_records) == 23  # P1(5)+P2(1)+P3(14)+P4(3) (SD-15 no silent skip)
        bundle_doc = export_audit_bundle(gate_records, event_store=store, workspace_id=ws)
        assert bundle_doc["exported_count"] == 23
        assert scan_emitted_digests({"bundle_digest": "sha256:" + bundle_doc["bundle_sha256"]}) == []

        import json, os
        out_file = tmp_path / "b6c_export.json"
        out_file.write_text(json.dumps(bundle_doc, sort_keys=True, indent=2) + "\n", encoding="utf-8", newline="\n")
        fd, loaded = open_bundle_readonly(out_file)
        try:
            assert loaded["bundle_sha256"] == bundle_doc["bundle_sha256"]
        finally:
            os.close(fd)

        st_replay = store.replay(ws)
        assert S.engineering_state_digest(st_replay) == S.engineering_state_digest(st_live)
    finally:
        store.close()
