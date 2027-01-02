"""S-Class Production Command Line Interface (CLI).

Wraps SClassControlPlane without maintaining independent state or authorization logic.
All user operations submit canonical Command objects to the single authority runtime.
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import sys

from sclass_semantics_v6_0_1 import ChainStatus
from sclass.client import SClassClient
from sclass.lifecycle.run import run_t0_product_flow
from sclass.lifecycle.t0_authority import T0AuthorityError, validate_t0_authority_bundle
from sclass.knowledge.lint import get_kernel_baseline_version, lint_knowledge_pack
from sclass.knowledge.manifest import load_pack_manifest
from sclass.knowledge.normalize import inspect_advisory_egm_pack
from sclass.knowledge.projection import project_pack_lifecycle
from sclass.knowledge.provenance import verify_pack_provenance_and_license
from sclass.knowledge.resolve import load_overlay_file, resolve_knowledge_packs
from sclass.knowledge.decisions import append_decision_record, default_decision_log_path, load_decision_log
from sclass.knowledge.migration import PackMigrationError, compute_migration_projection_digest, project_pack_migration
from sclass.knowledge.trust import verify_pack_signature
from sclass.knowledge.verify import verify_and_resolve_pack
from sclass.lifecycle.knowledge_gates import produce_pd_ch6_003_pack_activation
from sclass.product.check_registry import CHECK_REGISTRY


def cmd_init(args: argparse.Namespace) -> None:
    client = SClassClient.connect(args.db)
    state = client.get_state(args.workspace)
    print(f"Initialized workspace '{args.workspace}' (Head sequence: {state.event_sequence})")
    client.close()


def cmd_status(args: argparse.Namespace) -> None:
    client = SClassClient.connect(args.db)
    state = client.get_state(args.workspace)
    chain = client.verify_chain(args.workspace)
    print(f"Workspace: {state.workspace_id}")
    print(f"Sequence:  {state.event_sequence}")
    print(f"Revision:  {state.state_revision[:24]}...")
    print(f"Chain:     {chain.value}")
    client.close()


def cmd_audit(args: argparse.Namespace) -> None:
    if getattr(args, "audit_subcommand", None) == "export":
        cmd_audit_export(args)
        return
    if getattr(args, "audit_subcommand", None) == "view":
        cmd_audit_view(args)
        return
    client = SClassClient.connect(args.db)
    status = client.verify_chain(args.workspace)
    print(f"Hash Chain Audit: {status.value}")
    if status is not ChainStatus.VALID:
        sys.exit(1)
    client.close()


def cmd_audit_export(args: argparse.Namespace) -> None:
    from sclass.product.audit_export import (
        AuditBundleReconstructionError,
        AuditBundleTamperError,
        export_audit_bundle,
        open_bundle_readonly,
        rerun_bundle_gates,
        write_audit_bundle,
    )

    out_path = pathlib.Path(args.out)
    source_bundle_arg = getattr(args, "source_bundle", None)
    if not source_bundle_arg:
        print(
            "ERROR: audit export requires --source-bundle pointing to a recorded run bundle "
            "(refusing to synthesize empty {} gate inputs; DEBT-18).",
            file=sys.stderr,
        )
        sys.exit(2)
    source_path = pathlib.Path(source_bundle_arg)
    if not source_path.is_file():
        print(f"ERROR: recorded bundle not found: {source_path}", file=sys.stderr)
        sys.exit(1)
    try:
        fd, loaded = open_bundle_readonly(source_path)
        os.close(fd)
        replayed = rerun_bundle_gates(loaded, authority=None)
    except (AuditBundleTamperError, AuditBundleReconstructionError, ValueError) as exc:
        print(f"ERROR: recorded bundle integrity check failed: {exc}", file=sys.stderr)
        sys.exit(1)
    records = []
    for gate_entry, replay_out in zip(loaded.get("gates", ()), replayed):
        records.append({
            "must_id": gate_entry["must_id"],
            "inputs": dict(gate_entry["inputs"]),
            "output": replay_out,
        })
    _es_dig = loaded.get("event_store_digest")
    if not _es_dig and isinstance(loaded.get("sources"), dict):
        _es_src = loaded["sources"].get("EventStore")
        if isinstance(_es_src, dict):
            _es_dig = _es_src.get("digest")
    bundle = export_audit_bundle(
        records,
        workspace_id=loaded.get("workspace_id", getattr(args, "workspace", "default")),
        event_store_digest=_es_dig,
        max_entries=getattr(args, "max_entries", None),
        knowledge=loaded.get("knowledge"),
        source_sources=loaded.get("sources"),
    )
    write_audit_bundle(bundle, out_path)
    print(f"Audit bundle exported to {out_path} ({bundle['exported_count']} gates, sha256={bundle['bundle_sha256']})")


def cmd_audit_view(args: argparse.Namespace) -> None:
    from sclass.product.audit_export import open_bundle_readonly

    bundle_path = pathlib.Path(args.bundle)
    fd, loaded = open_bundle_readonly(bundle_path)
    try:
        print(f"Audit bundle verified (O_RDONLY): sha256={loaded['bundle_sha256']}")
        print(f"Gates exported: {loaded['exported_count']} (total={loaded['total_count']}, truncated={loaded['truncated']})")
        print("Authoritative sources:")
        for name, src in loaded.get("sources", {}).items():
            print(f"  - {name}: type={src.get('type')}, count={src.get('record_count')}")
    finally:
        os.close(fd)


def cmd_run(args: argparse.Namespace) -> None:
    client = SClassClient.connect(args.db)
    client.compile_and_submit_intent(args.intent, args.workspace)
    client.run_autonomous_cycle(args.workspace, ".")
    print(f"Executed intent: {args.intent}")
    client.close()


def cmd_verify(args: argparse.Namespace) -> None:
    client = SClassClient.connect(args.db)
    client.verify_obligations(args.workspace, ".")
    print("Verification complete.")
    client.close()


def cmd_release(args: argparse.Namespace) -> None:
    from sclass.product.registry import ProductReleaseVerdict

    client = SClassClient.connect(args.db)
    verdict = client.evaluate_and_release(args.workspace)
    print(f"Release verdict: {verdict.name}")
    if verdict is not ProductReleaseVerdict.READY:
        client.close()
        sys.exit(1)
    client.close()


def cmd_t0(args: argparse.Namespace) -> None:
    if getattr(args, "t0_subcommand", None) != "run":
        sys.exit(2)
    ws_root = pathlib.Path(args.t0_workspace).resolve()
    auth_path = pathlib.Path(args.authority)
    mode = "REHEARSAL" if args.rehearsal else "AUTHORITATIVE"
    try:
        authority = validate_t0_authority_bundle(auth_path, expected_mode=mode)
        res = run_t0_product_flow(
            workspace_root=ws_root,
            db_path=pathlib.Path(args.db),
            evidence_dir=ws_root / ".sclass" / "evidence",
            bundle_path=ws_root / ".sclass" / "t0_audit_bundle.json",
            workspace_id=args.workspace,
            authority=authority,
            plan_path=getattr(args, "plan", None),
        )
    except T0AuthorityError as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(2)
    print(
        f"T0 mode={res.authority_mode} events={res.event_count} mcp_ok={res.mcp_responses_ok} "
        f"replays_equal={res.replays_equal} live={res.live_digest} "
        f"replay1={res.replay_1_digest} replay2={res.replay_2_digest} bundle={res.bundle_sha256}"
    )
    if not res.replays_equal or not res.mcp_responses_ok:
        sys.exit(1)



def cmd_pack(args: argparse.Namespace) -> None:
    """Knowledge plane CLI: list | verify | resolve | activate | revoke (7e-3, SD-2/B7-R16)."""
    sub = args.pack_subcommand
    known_checks = frozenset(CHECK_REGISTRY.keys())
    ws_root = pathlib.Path(args.workspace).resolve()
    eff_log_path = default_decision_log_path(ws_root)

    if sub == "list":
        packs_dir = pathlib.Path(args.packs_dir)
        tp = pathlib.Path(args.trusted_publishers) if args.trusted_publishers else None
        out = []
        if packs_dir.is_dir():
            for child in sorted(packs_dir.iterdir()):
                if not child.is_dir():
                    continue
                if (child / "pack.json").is_file():
                    verdict = verify_and_resolve_pack(
                        child,
                        workspace_root=ws_root,
                        trusted_publishers_path=tp,
                        decision_log_path=eff_log_path,
                        known_check_ids=known_checks,
                    )
                    out.append({
                        "pack_id": verdict.pack.pack_id or child.name,
                        "version": verdict.pack.version,
                        "kind": "knowledge_pack",
                        "trust_tier": verdict.pack.manifest.get("trust_tier") if isinstance(verdict.pack.manifest, dict) else None,
                        "signature_verdict": verdict.signature.verdict,
                        "projection_state": verdict.projection_state,
                        "resolution_status": verdict.resolution_status,
                        "trusted": verdict.trusted,
                        "revoked": verdict.revoked,
                        "decision_log_valid": verdict.decision_log.valid,
                        "content_digest": verdict.pack.computed_content_digest,
                        "evidence_digest": verdict.pack.computed_evidence_digest,
                        "reasons": list(verdict.reasons),
                    })
                elif (child / "MANIFEST.json").is_file() and child.name == "egm-review":
                    ev = inspect_advisory_egm_pack(packs_dir.parent)
                    out.append({
                        "pack_id": ev.pack_name,
                        "version": "0997679a1cc3cfe09206160a85f9379f47101053",
                        "kind": "advisory_pack",
                        "trust_tier": ev.trust_level,
                        "signature_verdict": "UNQUALIFIED_ADVISORY",
                        "projection_state": "CANDIDATE",
                        "resolution_status": "ADVISORY_UNQUALIFIED",
                        "trusted": False,
                        "content_digest": ev.manifest_digest,
                    })
        log_st = load_decision_log(eff_log_path)
        mig_decisions = [r for r in log_st.records if r.get("action") == "MIGRATE"]
        print(json.dumps({
            "packs": out,
            "migration_decisions": mig_decisions,
            "decision_log_path": str(eff_log_path),
            "decision_log_valid": log_st.valid,
            "decision_log_head_digest": log_st.head_digest,
            "decision_log_record_count": len(log_st.records),
        }, sort_keys=True, indent=2))
        return

    if sub == "verify":
        pdir = pathlib.Path(args.pack_dir)
        tp = pathlib.Path(args.trusted_publishers) if args.trusted_publishers else None
        lp_path = pathlib.Path(args.license_policy) if args.license_policy else None
        verdict = verify_and_resolve_pack(
            pdir,
            workspace_root=ws_root,
            trusted_publishers_path=tp,
            license_policy_path=lp_path,
            decision_log_path=eff_log_path,
            known_check_ids=known_checks,
        )
        payload = {
            "pack_id": verdict.pack.pack_id,
            "version": verdict.pack.version,
            "schema_valid": verdict.pack.ok_schema,
            "content_digest": verdict.pack.computed_content_digest,
            "content_digest_matches": verdict.pack.content_digest_matches,
            "evidence_digest": verdict.pack.computed_evidence_digest,
            "evidence_digest_matches": verdict.pack.evidence_digest_matches,
            "signature_valid": verdict.signature.valid,
            "signature_verdict": verdict.signature.verdict,
            "license_verified": verdict.provenance.license_verified,
            "provenance_verified": verdict.provenance.provenance_verified,
            "public_url_only": verdict.provenance.public_url_only,
            "quarantined": verdict.lint.quarantined,
            "revoked": verdict.revoked,
            "decision_log_valid": verdict.decision_log.valid,
            "projection_state": verdict.projection_state,
            "resolution_status": verdict.resolution_status,
            "trusted": verdict.trusted,
            "reasons": list(verdict.reasons),
        }
        print(json.dumps(payload, sort_keys=True, indent=2))
        if verdict.revoked:
            sys.exit(5)
        if not verdict.pack.ok_schema or not verdict.pack.content_digest_matches or not verdict.pack.evidence_digest_matches:
            sys.exit(1)
        if not verdict.signature.valid:
            sys.exit(2)
        if not verdict.provenance.license_verified or not verdict.provenance.provenance_verified or verdict.provenance.public_url_only:
            sys.exit(3)
        if verdict.lint.quarantined:
            sys.exit(4)
        return

    if sub == "resolve":
        pack_checks: list[str] = []
        if args.pack_dir:
            loaded = load_pack_manifest(pathlib.Path(args.pack_dir))
            if isinstance(loaded.manifest, dict):
                pack_checks = list(loaded.manifest.get("check_refs", ()))
        org_ov = load_overlay_file(pathlib.Path(args.org_overlay)) if args.org_overlay else None
        proj_ov = load_overlay_file(pathlib.Path(args.project_overlay)) if args.project_overlay else None
        pol_checks = [c for c in (args.policy_checks.split(",") if args.policy_checks else []) if c]
        res = resolve_knowledge_packs(
            policy_checks=pol_checks,
            selected_pack_checks=pack_checks,
            org_overlay=org_ov,
            project_overlay=proj_ov,
            known_check_ids=known_checks,
        )
        print(json.dumps({
            "resolution_digest": res.resolution_digest,
            "precedence_deterministic": res.precedence_deterministic,
            "lower_tier_removes_mandatory": res.lower_tier_removes_mandatory,
            "effective_checks": list(res.effective_checks),
            "rejected_conflicts": list(res.rejected_conflicts),
        }, sort_keys=True, indent=2))
        if not res.precedence_deterministic or res.lower_tier_removes_mandatory:
            sys.exit(5)
        return

    if sub in ("activate", "revoke"):
        if (
            type(args.pack_id) is not str
            or not args.pack_id.strip()
            or "/" in args.pack_id
            or "\\" in args.pack_id
            or ".." in pathlib.PurePosixPath(args.pack_id).parts
            or args.pack_id != args.pack_id.strip()
        ):
            print(json.dumps({
                "action": sub,
                "pack_id": args.pack_id,
                "status": "INVALID_PACK_ID",
                "reason": "pack_id_must_not_contain_path_separators_or_parent_refs",
            }, sort_keys=True, indent=2))
            sys.exit(2)
        auth_path = args.authority
        if not auth_path:
            print(json.dumps({
                "action": sub,
                "pack_id": args.pack_id,
                "status": "BLOCKED_ON_HUMAN",
                "reason": "missing_human_authority_bundle",
            }, sort_keys=True, indent=2))
            sys.exit(6)
        ap = pathlib.Path(auth_path)
        try:
            eff_mode = "REHEARSAL" if args.rehearsal else "AUTHORITATIVE"
            validated = validate_t0_authority_bundle(ap, expected_mode=eff_mode)
            auth_bytes = ap.read_bytes()
        except (OSError, ValueError, T0AuthorityError) as exc:
            print(json.dumps({
                "action": sub,
                "pack_id": args.pack_id,
                "status": "BLOCKED_ON_HUMAN",
                "reason": f"invalid_authority_bundle:{exc}",
            }, sort_keys=True, indent=2))
            sys.exit(6)

        import hashlib
        auth_dig = "sha256:" + hashlib.sha256(auth_bytes).hexdigest()
        packs_dir = pathlib.Path(args.packs_dir) if args.packs_dir else (ws_root / "packs")
        pack_dir = packs_dir / args.pack_id
        if not pack_dir.is_dir() or not (pack_dir / "pack.json").is_file():
            print(json.dumps({
                "action": sub,
                "pack_id": args.pack_id,
                "status": "PACK_NOT_FOUND",
                "reason": f"pack_dir_missing:{pack_dir}",
            }, sort_keys=True, indent=2))
            sys.exit(3)
        tp_opt = pathlib.Path(args.trusted_publishers) if getattr(args, "trusted_publishers", None) else None
        lp_opt = pathlib.Path(args.license_policy) if getattr(args, "license_policy", None) else None
        pf_opt = None
        if getattr(args, "policy_floors", None):
            raw_pf = json.loads(pathlib.Path(args.policy_floors).read_text(encoding="utf-8"))
            if isinstance(raw_pf, dict):
                pf_opt = {str(k): v for k, v in raw_pf.items() if type(v) is int}
        qual_recs: list[dict[str, object]] = []
        if getattr(args, "qualification_record", None):
            qraw = json.loads(pathlib.Path(args.qualification_record).read_text(encoding="utf-8"))
            if isinstance(qraw, list):
                qual_recs = [r for r in qraw if isinstance(r, dict)]
            elif isinstance(qraw, dict):
                qual_recs = [qraw]
        verdict = verify_and_resolve_pack(
            pack_dir,
            workspace_root=ws_root,
            trusted_publishers_path=tp_opt,
            license_policy_path=lp_opt,
            active_policy_floors=pf_opt,
            decision_log_path=eff_log_path,
            known_check_ids=known_checks,
            qualification_records=qual_recs,
        )
        if not verdict.pack.ok_schema or not verdict.pack.computed_content_digest:
            print(json.dumps({
                "action": sub,
                "pack_id": args.pack_id,
                "status": "PACK_INVALID",
                "reason": list(verdict.pack.errors) or ["content_digest_missing"],
            }, sort_keys=True, indent=2))
            sys.exit(4)
        # A6: bind approval bundle scope strictly to pack:<action>:<pack_id>:<content_digest>
        expected_scope = f"pack:{sub}:{args.pack_id}:{verdict.pack.computed_content_digest}"
        matching_approvals = [a for a in validated.approvals if a.scope == expected_scope]
        if not matching_approvals:
            print(json.dumps({
                "action": sub,
                "pack_id": args.pack_id,
                "status": "BLOCKED_ON_HUMAN",
                "reason": f"approval_scope_mismatch:expected={expected_scope}",
            }, sort_keys=True, indent=2))
            sys.exit(6)
        pack_ver = str(verdict.pack.version or "UNKNOWN")
        stack_ids = verdict.pack.manifest.get("supported_stack_ids") if isinstance(verdict.pack.manifest, dict) else None
        stack_id = (
            stack_ids[0].strip()
            if isinstance(stack_ids, list) and stack_ids and type(stack_ids[0]) is str and stack_ids[0].strip()
            else ""
        )
        kver = get_kernel_baseline_version()

        if sub == "activate":
            gate_out, gate_rec = produce_pd_ch6_003_pack_activation(
                pack_id=args.pack_id,
                version=pack_ver,
                kernel_version=kver,
                stack_id=stack_id,
                adapter_families=list(verdict.stack_pack.declared_families),
                qualification_records=qual_recs,
                revocation_records=verdict.revocation_records,
                authority=None,  # production CLI has no injected evaluator authority; inspect derived inputs directly
            )
            derived_q = bool(gate_rec["inputs"].get("scope_specific_qualification"))
            derived_r = bool(gate_rec["inputs"].get("effective_revocation_present"))
            if not derived_q or derived_r:
                print(json.dumps({
                    "action": "activate",
                    "pack_id": args.pack_id,
                    "version": pack_ver,
                    "status": "MISSING[PD-CH6-003]",
                    "scope_specific_qualification": derived_q,
                    "effective_revocation_present": derived_r,
                    "reasons": gate_rec["reasons"],
                }, sort_keys=True, indent=2))
                sys.exit(7)

        rec = append_decision_record(
            eff_log_path,
            action="ACTIVATE" if sub == "activate" else "REVOKE",
            pack_id=args.pack_id,
            version=pack_ver,
            manifest_bytes_digest=verdict.pack.manifest_bytes_digest or "MISSING",
            content_digest=verdict.pack.computed_content_digest or "MISSING",
            evidence_digest=verdict.pack.computed_evidence_digest or "MISSING",
            kernel_version=kver,
            stack_id=stack_id,
            authority_bundle_digest=auth_dig,
        )
        print(json.dumps({
            "action": sub,
            "pack_id": args.pack_id,
            "version": pack_ver,
            "status": "REVOKED_RECORDED" if sub == "revoke" else "ACTIVATED_RECORDED",
            "authority_mode": validated.authority_mode,
            "decision_log_path": str(eff_log_path),
            "record_digest": rec["record_digest"],
        }, sort_keys=True, indent=2))
        return

    if sub == "migrate":
        step_packs: list[object] = []
        if getattr(args, "step_packs", None):
            raw_sp = json.loads(pathlib.Path(args.step_packs).read_text(encoding="utf-8"))
            if not isinstance(raw_sp, list):
                print(json.dumps({"action": "migrate", "status": "INVALID", "reason": "step_packs_must_be_list"}, sort_keys=True, indent=2))
                sys.exit(2)
            step_packs = raw_sp
        try:
            proj = project_pack_migration(
                old_digest=args.old,
                new_digest=args.new,
                step_packs=step_packs,
            )
        except PackMigrationError as exc:
            print(json.dumps({"action": "migrate", "status": "INVALID", "reason": str(exc)}, sort_keys=True, indent=2))
            sys.exit(2)

        if not getattr(args, "confirm", False):
            print(json.dumps({
                "action": "migrate",
                "status": "PROJECTION_ONLY",
                "projection": proj,
            }, sort_keys=True, indent=2))
            return

        auth_path = getattr(args, "authority", None)
        if not auth_path:
            print(json.dumps({
                "action": "migrate",
                "status": "BLOCKED_ON_HUMAN",
                "reason": "missing_human_authority_bundle",
                "projection": proj,
            }, sort_keys=True, indent=2))
            sys.exit(6)
        ap = pathlib.Path(auth_path)
        try:
            eff_mode = "REHEARSAL" if args.rehearsal else "AUTHORITATIVE"
            validated = validate_t0_authority_bundle(ap, expected_mode=eff_mode)
            auth_bytes = ap.read_bytes()
        except (OSError, ValueError, T0AuthorityError) as exc:
            print(json.dumps({
                "action": "migrate",
                "status": "BLOCKED_ON_HUMAN",
                "reason": f"invalid_authority_bundle:{exc}",
                "projection": proj,
            }, sort_keys=True, indent=2))
            sys.exit(6)

        import hashlib
        auth_dig = "sha256:" + hashlib.sha256(auth_bytes).hexdigest()
        proj_dig = compute_migration_projection_digest(proj)
        kver = get_kernel_baseline_version()
        rec = append_decision_record(
            eff_log_path,
            action="MIGRATE",
            pack_id=args.pack_id,
            version="migration",
            manifest_bytes_digest=proj["old_digest"],
            content_digest=proj["new_digest"],
            evidence_digest=proj_dig,
            kernel_version=kver,
            stack_id=args.stack_id,
            authority_bundle_digest=auth_dig,
        )
        print(json.dumps({
            "action": "migrate",
            "pack_id": args.pack_id,
            "status": "DECISION_RECORDED",
            "authority_mode": validated.authority_mode,
            "decision_log_path": str(eff_log_path),
            "record_digest": rec["record_digest"],
            "projection": proj,
        }, sort_keys=True, indent=2))
        return

def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="S-Class Authority & Control Plane CLI")
    parser.add_argument("--db", default="sclass.sqlite", help="Path to SQLite authority database")
    parser.add_argument("--workspace", default="default", help="Workspace identifier")

    subparsers = parser.add_subparsers(dest="command", required=True)

    init_parser = subparsers.add_parser("init", help="Initialize workspace authority")
    init_parser.set_defaults(func=cmd_init)

    status_parser = subparsers.add_parser("status", help="Display canonical workspace status")
    status_parser.set_defaults(func=cmd_status)

    audit_parser = subparsers.add_parser("audit", help="Verify cryptographic event hash chain or manage audit bundles")
    audit_subparsers = audit_parser.add_subparsers(dest="audit_subcommand")

    audit_export_parser = audit_subparsers.add_parser("export", help="Export audit bundle")
    audit_export_parser.add_argument("--out", default="audit_bundle.json", help="Path to export bundle JSON")
    audit_export_parser.add_argument("--source-bundle", default=None, help="Path to a recorded run audit bundle JSON containing real gate inputs")
    audit_export_parser.add_argument("--max-entries", type=int, default=None, help="Max entries to export")
    audit_export_parser.set_defaults(func=cmd_audit_export)

    audit_view_parser = audit_subparsers.add_parser("view", help="View audit bundle with O_RDONLY verification")
    audit_view_parser.add_argument("bundle", help="Path to audit bundle JSON")
    audit_view_parser.set_defaults(func=cmd_audit_view)

    audit_parser.set_defaults(func=cmd_audit)

    run_parser = subparsers.add_parser("run", help="Run autonomous cycle for intent")
    run_parser.add_argument("intent", help="The intent to execute")
    run_parser.set_defaults(func=cmd_run)

    verify_parser = subparsers.add_parser("verify", help="Verify obligations")
    verify_parser.set_defaults(func=cmd_verify)

    release_parser = subparsers.add_parser("release", help="Evaluate and release")
    release_parser.set_defaults(func=cmd_release)

    t0_parser = subparsers.add_parser("t0", help="Block 6 T0 vertical slice runner")
    t0_sub = t0_parser.add_subparsers(dest="t0_subcommand", required=True)
    t0_run = t0_sub.add_parser("run", help="Run T0 vertical slice")
    t0_run.add_argument("--workspace", dest="t0_workspace", required=True, help="Target workspace directory")
    t0_run.add_argument("--authority", required=True, help="Path to owner authority bundle JSON")
    t0_run.add_argument("--rehearsal", action="store_true", help="Run in REHEARSAL mode")
    t0_run.add_argument("--plan", default=None, help="Path to T0 PLAN_DECLARATION JSON (default product/t0_plan.json)")
    t0_run.set_defaults(func=cmd_t0)

    pack_parser = subparsers.add_parser("pack", help="Block 7 knowledge pack commands")
    pack_sub = pack_parser.add_subparsers(dest="pack_subcommand", required=True)
    p_list = pack_sub.add_parser("list", help="List available knowledge and advisory packs")
    p_list.add_argument("--packs-dir", default="packs", help="Packs directory")
    p_list.add_argument("--trusted-publishers", default=None, help="Trusted publishers JSON path")
    p_list.set_defaults(func=cmd_pack)
    p_verify = pack_sub.add_parser("verify", help="Verify a knowledge pack (read-only)")
    p_verify.add_argument("pack_dir", help="Pack directory")
    p_verify.add_argument("--trusted-publishers", default=None, help="Trusted publishers JSON path")
    p_verify.add_argument("--license-policy", default=None, help="License policy JSON path")
    p_verify.set_defaults(func=cmd_pack)
    p_resolve = pack_sub.add_parser("resolve", help="Resolve packs and overlays by Master 6.2 precedence")
    p_resolve.add_argument("--pack-dir", default=None, help="Selected pack directory")
    p_resolve.add_argument("--policy-checks", default="", help="Comma-separated policy mandatory check ids")
    p_resolve.add_argument("--org-overlay", default=None, help="Organization overlay JSON path")
    p_resolve.add_argument("--project-overlay", default=None, help="Project overlay JSON path")
    p_resolve.set_defaults(func=cmd_pack)
    for _act in ("activate", "revoke"):
        _pa = pack_sub.add_parser(_act, help=f"{_act.title()} a knowledge pack (requires HUMAN authority)")
        _pa.add_argument("pack_id", help="Pack identifier")
        _pa.add_argument("--authority", default=None, help="Path to signed HUMAN authority bundle JSON")
        _pa.add_argument("--rehearsal", action="store_true", help="Allow REHEARSAL authority bundle")
        _pa.add_argument("--packs-dir", default=None, help="Packs directory (default <workspace>/packs)")
        _pa.add_argument("--qualification-record", default=None, help="Optional qualification record JSON (rehearsal)")
        _pa.add_argument("--trusted-publishers", default=None, help="Trusted publishers JSON path")
        _pa.add_argument("--license-policy", default=None, help="License policy JSON path")
        _pa.add_argument("--policy-floors", default=None, help="Active policy floors JSON path")
        _pa.set_defaults(func=cmd_pack)
    p_mig = pack_sub.add_parser("migrate", help="Project explicit pack migration (Master 6.6)")
    p_mig.add_argument("--old", required=True, help="Old pack content digest (sha256:...)")
    p_mig.add_argument("--new", required=True, help="New pack content digest (sha256:...)")
    p_mig.add_argument("--step-packs", default=None, help="Optional JSON file containing step_pack entries")
    p_mig.add_argument("--pack-id", default="python-backend", help="Pack identifier for decision log entry")
    p_mig.add_argument("--stack-id", default="python-backend", help="Stack identifier for decision log entry")
    p_mig.add_argument("--confirm", action="store_true", help="Explicitly record MIGRATE decision in decisions.jsonl")
    p_mig.add_argument("--authority", default=None, help="Path to signed HUMAN authority bundle JSON (required with --confirm)")
    p_mig.add_argument("--rehearsal", action="store_true", help="Allow REHEARSAL authority bundle")
    p_mig.set_defaults(func=cmd_pack)


    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
