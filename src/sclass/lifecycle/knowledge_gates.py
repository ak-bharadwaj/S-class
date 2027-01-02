"""Block 7 MUST producers (WI-300..302): derives every input from sclass.knowledge and kernel records.

Calls ONLY ``sclass.product.registry.evaluate(must_id, evidence, authority=...)``.
Zero literal verification-fact booleans or fallback constants (V13 clean).
"""
from __future__ import annotations

import pathlib
from typing import AbstractSet, Any, Dict, Mapping, Optional, Sequence, Tuple

from sclass.guidance.steppack import (
    DEFAULT_COMPILER_VERSION,
    CompiledStepPackResult,
    compute_compiler_digest,
)
from sclass.config.canonical import strict_json_loads
from sclass.knowledge.decisions import (
    default_decision_log_path,
    derive_pack_decision_state,
    load_decision_log,
)
from sclass.knowledge.lint import LintOutcome, get_kernel_baseline_version, lint_knowledge_pack
from sclass.knowledge.manifest import LoadedPack, load_pack_manifest
from sclass.knowledge.migration import project_pack_migration, project_revocation_invalidation
from sclass.knowledge.pinning import pinnable_digests
from sclass.knowledge.verify import VerifiedPackVerdict, verify_and_resolve_pack
from sclass.knowledge.normalize import (
    AdvisoryPackVerdict,
    ExternalToolTrustOutcome,
    NormalizationOutcome,
    derive_external_tool_trust,
    inspect_advisory_egm_pack,
    normalize_process_source,
)
from sclass.knowledge.playbook import (
    PlaybookCheckResult,
    StackPackCheckResult,
    verify_playbook_content,
    verify_stack_pack_adapters,
)
from sclass.knowledge.projection import project_pack_lifecycle, verify_projection_purity
from sclass.knowledge.provenance import ProvenanceLicenseOutcome, verify_pack_provenance_and_license
from sclass.knowledge.qualification import (
    build_pack_qualification_record,
    derive_activation_facts,
    resolve_qualification_evidence_ref,
)
from sclass.knowledge.resolve import ResolutionOutcome, resolve_knowledge_packs
from sclass.knowledge.trust import SignatureVerificationOutcome, verify_pack_signature
from sclass.lifecycle.collectors.digests import is_canonical_digest
from sclass.product.check_registry import CHECK_REGISTRY
from sclass.product.gate import GateOutput
from sclass.product.registry import RegistryAuthority, evaluate

KNOWN_CHECK_IDS: frozenset[str] = frozenset(CHECK_REGISTRY.keys())

BLOCK7_MUST_IDS: Tuple[str, ...] = (
    "PD-CH3-006",
    "PD-CH6-003",
    "PD-CH6-006",
    "PD-CH6-007",
    "PD-CH6-008",
    "PD-CH6-009",
    "PD-CH6-010",
    "PD-CH6-011",
    "PD-CH6-012",
    "PD-CH6-013",
    "PD-CH6-014",
    "PD-CH7-015",
)


def _eval_with_record(
    must_id: str,
    inputs: Dict[str, Any],
    *,
    source_ref: str,
    authority: Optional[RegistryAuthority],
    reasons: Sequence[str] = (),
) -> Tuple[GateOutput, Dict[str, Any]]:
    out = evaluate(must_id, inputs, authority=authority)
    rec_inputs = dict(inputs)
    rec_inputs["_sources"] = {"source_ref": source_ref}
    rec: Dict[str, Any] = {
        "must_id": must_id,
        "state": out.state.value,
        "detail": out.detail,
        "inputs": rec_inputs,
        "output": {"state": out.state.value, "detail": out.detail},
        "source_ref": source_ref,
        "reasons": list(reasons),
    }
    return out, rec


def produce_pd_ch6_007_package_metadata(
    pack: LoadedPack,
    sig_outcome: SignatureVerificationOutcome,
    prov_outcome: ProvenanceLicenseOutcome,
    *,
    authority: Optional[RegistryAuthority],
) -> Tuple[GateOutput, Dict[str, Any]]:
    """PD-CH6-007: closed schema, content digest, provenance, license, capabilities, signature."""
    m = pack.manifest
    has_caps = bool(m.get("capabilities")) if isinstance(m, Mapping) else bool(m)
    has_digest = bool(pack.content_digest_matches and pack.computed_content_digest)
    has_prov = bool(prov_outcome.provenance_verified)
    has_lic = bool(prov_outcome.license_verified)
    has_sig = bool(sig_outcome.valid)
    has_evidence = bool(pack.evidence_digest_matches)
    tt = m.get("trust_tier") if isinstance(m, Mapping) else None
    rev_ref = m.get("revocation_ref") if isinstance(m, Mapping) else None
    manifest_blocked = (tt in ("REVOKED", "QUARANTINED")) or (rev_ref is not None)
    meta = {
        "closed_schema": pack.ok_schema if pack.ok_schema else None,
        "content_digest": pack.computed_content_digest if (has_digest and has_evidence) else None,
        "provenance": m.get("provenance_refs") if (has_prov and has_evidence) else None,
        "license_reference": m.get("license_id") if (has_lic and has_evidence) else None,
        "declared_capability_set": m.get("capabilities") if has_caps else None,
        "signature_binding": sig_outcome.publisher_key_ref if (has_sig and has_evidence and not manifest_blocked) else None,
    }
    reasons = list(pack.errors) + list(prov_outcome.reasons)
    if tt in ("REVOKED", "QUARANTINED"):
        reasons.append(f"manifest_trust_tier:{tt}")
    if rev_ref is not None:
        reasons.append("manifest_revocation_ref_present")
    if not sig_outcome.valid:
        reasons.append(sig_outcome.verdict)
    return _eval_with_record(
        "PD-CH6-007",
        {"package_metadata": meta},
        source_ref=f"pack:{pack.pack_id}@{pack.version}",
        authority=authority,
        reasons=reasons,
    )


def produce_pd_ch6_008_precedence_and_conflicts(
    resolution: ResolutionOutcome,
    *,
    authority: Optional[RegistryAuthority],
) -> Tuple[GateOutput, Dict[str, Any]]:
    """PD-CH6-008: deterministic precedence without lower-tier removal of mandatory checks."""
    return _eval_with_record(
        "PD-CH6-008",
        {
            "precedence_deterministic": resolution.precedence_deterministic,
            "lower_tier_removes_mandatory": resolution.lower_tier_removes_mandatory,
        },
        source_ref=f"resolution:{resolution.resolution_digest}",
        authority=authority,
        reasons=resolution.rejected_conflicts,
    )


def produce_pd_ch6_009_lifecycle_projection(
    *,
    authority: Optional[RegistryAuthority],
) -> Tuple[GateOutput, Dict[str, Any]]:
    """PD-CH6-009: lifecycle labels are pure evidence projections, never a state machine."""
    is_proj, has_sm = verify_projection_purity()
    return _eval_with_record(
        "PD-CH6-009",
        {
            "is_evidence_projection": is_proj,
            "independent_state_machine": has_sm,
        },
        source_ref="ast:sclass.knowledge.projection",
        authority=authority,
    )


def produce_pd_ch6_010_quarantine_conditions(
    lint_outcome: LintOutcome,
    *,
    playbook_result: Optional[PlaybookCheckResult] = None,
    authority: Optional[RegistryAuthority],
) -> Tuple[GateOutput, Dict[str, Any]]:
    """PD-CH6-010: unknown checks, weakened floors, invalid signature, compat, capabilities, or playbook defects."""
    pb_bad = (
        playbook_result is not None
        and (
            (not playbook_result.valid)
            or bool(playbook_result.brand_violations)
            or bool(playbook_result.unknown_check_refs)
            or bool(playbook_result.invalid_items)
        )
    )
    reasons = list(lint_outcome.reasons)
    if pb_bad and playbook_result is not None:
        reasons.extend(playbook_result.reasons)
    return _eval_with_record(
        "PD-CH6-010",
        {
            "unknown_checks": bool(lint_outcome.unknown_checks) or (playbook_result is not None and bool(playbook_result.unknown_check_refs)),
            "weakened_floors": bool(lint_outcome.weakened_floors),
            "invalid_signature": lint_outcome.invalid_signature,
            "unsupported_compatibility": lint_outcome.unsupported_compatibility,
            "quarantined": lint_outcome.quarantined or pb_bad,
        },
        source_ref="sclass.knowledge.lint",
        authority=authority,
        reasons=reasons,
    )


def produce_pd_ch6_011_license_provenance_verification(
    prov_outcome: ProvenanceLicenseOutcome,
    *,
    authority: Optional[RegistryAuthority],
) -> Tuple[GateOutput, Dict[str, Any]]:
    """PD-CH6-011: licence and provenance verified with explicit permissions (not URL-only)."""
    return _eval_with_record(
        "PD-CH6-011",
        {
            "license_verified": prov_outcome.license_verified,
            "provenance_verified": prov_outcome.provenance_verified,
            "public_url_only": prov_outcome.public_url_only,
        },
        source_ref="sclass.knowledge.provenance",
        authority=authority,
        reasons=prov_outcome.reasons,
    )


def produce_pd_ch6_012_steppack_digest_pinning(
    step_packs: Sequence[CompiledStepPackResult],
    *,
    verdict: VerifiedPackVerdict,
    active_sessions: Optional[Sequence[Any]] = None,
    authority: Optional[RegistryAuthority],
) -> Tuple[GateOutput, Dict[str, Any]]:
    """PD-CH6-012: in-flight StepPacks pin resolved content digests (via verdict) and recomputed compiler_digest (FO5 G6)."""
    if active_sessions is not None:
        in_flight = bool(active_sessions)
    else:
        in_flight = any(
            isinstance(sp, CompiledStepPackResult) and bool(dict(sp.anchors).get("state_binding_digest"))
            for sp in step_packs
        )
    raw_expected = pinnable_digests(verdict)
    expected_set = {d for d in raw_expected if type(d) is str and is_canonical_digest(d)}
    all_satisfied = in_flight and bool(step_packs) and all(
        getattr(sp, "gate_output", None) == "SATISFIED" for sp in step_packs
    )
    content_ok = all_satisfied and bool(expected_set) and all(
        expected_set.issubset(set(dict(sp.anchors).get("selected_skill_pack_digests", ())))
        for sp in step_packs
    )
    compiler_ok = all_satisfied and all(
        type(sp.compiler_digest) is str
        and is_canonical_digest(sp.compiler_digest)
        and sp.compiler_digest == compute_compiler_digest(
            str(dict(sp.anchors).get("compiler_version") or DEFAULT_COMPILER_VERSION)
        )
        for sp in step_packs
    )
    reasons: list[str] = []
    if in_flight and not all_satisfied:
        reasons.append("steppack_not_satisfied")
    if in_flight and not content_ok:
        reasons.append("steppack_missing_expected_content_digest_pin")
    if in_flight and not compiler_ok:
        reasons.append("steppack_missing_canonical_compiler_digest")
    return _eval_with_record(
        "PD-CH6-012",
        {
            "in_flight": in_flight,
            "content_digest_pinned": content_ok if in_flight else None,
            "compiler_digest_pinned": compiler_ok if in_flight else None,
        },
        source_ref=f"steppacks:{len(step_packs)}",
        authority=authority,
        reasons=reasons,
    )


def produce_pd_ch6_013_stack_pack_adapters(
    stack_result: StackPackCheckResult,
    *,
    revoked_digest: Optional[str] = None,
    step_packs: Sequence[Any] = (),
    authority: Optional[RegistryAuthority],
) -> Tuple[GateOutput, Dict[str, Any]]:
    """PD-CH6-013: v1 stack pack references qualified adapter families or blocks applicable checks."""
    qual_set = set(stack_result.qualified_families)
    stack_valid = bool(stack_result.valid) and bool(stack_result.declared_families)
    stack_payload: Dict[str, Any] = (
        {
            "adapter_capability_families": {
                fam: {
                    "qualified": fam in qual_set,
                    "applicable_checks": [fam],
                }
                for fam in stack_result.declared_families
            },
            "explicitly_blocked_checks": list(stack_result.blocked_families),
            "explicitly_blocks_applicable_checks": stack_result.explicitly_blocks_applicable_checks,
        }
        if stack_valid
        else {}
    )
    extra_reasons = list(stack_result.reasons)
    if not stack_result.valid:
        extra_reasons.append("stack_pack_invalid")
    if revoked_digest is not None and type(revoked_digest) is str and is_canonical_digest(revoked_digest):
        inv = project_revocation_invalidation(revoked_digest=revoked_digest, step_packs=step_packs)
        if inv["affected_tasks"]:
            extra_reasons.append(f"revocation_invalidates_from:{inv['replay_point']}")
    return _eval_with_record(
        "PD-CH6-013",
        {"stack_pack": stack_payload},
        source_ref="sclass.knowledge.playbook:stack_pack",
        authority=authority,
        reasons=extra_reasons,
    )


def produce_pd_ch6_014_oss_qualification_record(
    record: Mapping[str, Any],
    *,
    migration_old_digest: Optional[str] = None,
    migration_new_digest: Optional[str] = None,
    step_packs: Sequence[Any] = (),
    pack_dir: Optional[pathlib.Path | str] = None,
    workspace_root: Optional[pathlib.Path | str] = None,
    known_digests: AbstractSet[str] = frozenset(),
    authority: Optional[RegistryAuthority],
) -> Tuple[GateOutput, Dict[str, Any]]:
    """PD-CH6-014: 16-field OSS qualification record envelope (honest UNVERIFIED; VERIFIED refs must resolve, FO5 G10)."""
    nested = record.get("fields") if isinstance(record, Mapping) else None
    if isinstance(nested, Mapping):
        flat: Dict[str, Any] = {}
        for top_key in ("status", "qualification_status"):
            if top_key in record:
                flat[top_key] = record[top_key]
        unsupported = False
        for fname, entry in nested.items():
            if isinstance(entry, Mapping):
                st = entry.get("status")
                eref = entry.get("evidence_ref")
                if st not in ("VERIFIED", "UNVERIFIED"):
                    unsupported = True
                elif st == "VERIFIED":
                    if not (type(eref) is str and eref.strip()):
                        unsupported = True
                    elif not resolve_qualification_evidence_ref(
                        eref,
                        pack_dir=pack_dir,
                        workspace_root=workspace_root,
                        known_digests=known_digests,
                    ):
                        unsupported = True
                flat[str(fname)] = eref if (type(eref) is str and eref.strip()) else st
            else:
                flat[str(fname)] = entry
        flat["unsupported_verified_claims"] = unsupported
        payload_rec: Dict[str, Any] = flat
    else:
        payload_rec = dict(record) if isinstance(record, Mapping) else {}
    mig_reasons: list[str] = []
    if migration_old_digest is not None and migration_new_digest is not None:
        proj = project_pack_migration(
            old_digest=migration_old_digest,
            new_digest=migration_new_digest,
            step_packs=step_packs,
        )
        mig_reasons.append(f"migration_requires_approval:{proj['replay_point'] or 'NONE'}")
    return _eval_with_record(
        "PD-CH6-014",
        {"record": payload_rec},
        source_ref="sclass.knowledge.qualification",
        authority=authority,
        reasons=mig_reasons,
    )


def produce_pd_ch6_003_pack_activation(
    *,
    pack_id: str,
    version: str,
    kernel_version: str,
    stack_id: str,
    adapter_families: Sequence[str],
    qualification_records: Sequence[Mapping[str, Any]],
    revocation_records: Sequence[Mapping[str, Any]],
    authority: Optional[RegistryAuthority],
) -> Tuple[GateOutput, Dict[str, Any]]:
    """PD-CH6-003: activation requires scope-specific qualification and no effective revocation."""
    scope_q, rev_present = derive_activation_facts(
        pack_id=pack_id,
        version=version,
        kernel_version=kernel_version,
        stack_id=stack_id,
        adapter_families=adapter_families,
        qualification_records=qualification_records,
        revocation_records=revocation_records,
    )
    reasons: list[str] = []
    if not scope_q:
        reasons.append("scope_specific_qualification_absent")
    if rev_present:
        reasons.append("effective_revocation_present")
    return _eval_with_record(
        "PD-CH6-003",
        {
            "scope_specific_qualification": scope_q,
            "effective_revocation_present": rev_present,
        },
        source_ref=f"activation:{pack_id}@{version}",
        authority=authority,
        reasons=reasons,
    )


def produce_pd_ch6_006_playbook_content(
    playbook_result: PlaybookCheckResult,
    *,
    authority: Optional[RegistryAuthority],
) -> Tuple[GateOutput, Dict[str, Any]]:
    """PD-CH6-006: v1 Python playbook content covers P0..P11 and adapter families."""
    pb_defective = (
        bool(playbook_result.unqualified_claimed_usable)
        or (not playbook_result.valid)
        or bool(playbook_result.brand_violations)
        or bool(playbook_result.unknown_check_refs)
        or bool(playbook_result.invalid_items)
    )
    pb_payload = {
        "phases": list(playbook_result.phases_covered),
        "adapter_families": list(playbook_result.playbook_content.get("adapter_families", ())),
        "unqualified_adapter_claimed_usable": pb_defective,
        "valid": playbook_result.valid,
        "brand_violations": list(playbook_result.brand_violations),
        "unknown_check_refs": list(playbook_result.unknown_check_refs),
        "invalid_items": list(playbook_result.invalid_items),
    }
    return _eval_with_record(
        "PD-CH6-006",
        {"playbook_content": pb_payload},
        source_ref="sclass.knowledge.playbook:content",
        authority=authority,
        reasons=playbook_result.reasons,
    )


def produce_pd_ch7_015_external_skill_normalization(
    norm_outcome: NormalizationOutcome,
    *,
    authority: Optional[RegistryAuthority],
) -> Tuple[GateOutput, Dict[str, Any]]:
    """PD-CH7-015: external process source normalized into S-Class checks, no alternate lifecycle."""
    return _eval_with_record(
        "PD-CH7-015",
        {
            "normalized_into_sclass_owned_checks": norm_outcome.normalized_into_sclass_owned_checks,
            "creates_alternate_lifecycle_or_loop": norm_outcome.creates_alternate_lifecycle_or_loop,
        },
        source_ref="sclass.knowledge.normalize",
        authority=authority,
        reasons=norm_outcome.reasons,
    )


def produce_pd_ch3_006_external_tool_candidate_trust(
    trust_outcome: ExternalToolTrustOutcome,
    *,
    authority: Optional[RegistryAuthority],
) -> Tuple[GateOutput, Dict[str, Any]]:
    """PD-CH3-006: external candidate tool trust bound to exact qualification record."""
    return _eval_with_record(
        "PD-CH3-006",
        {
            "tool_identity": trust_outcome.tool_identity_ref,
            "qualification_recorded": trust_outcome.qualification_recorded,
            "claimed_authoritative": trust_outcome.claimed_authoritative,
        },
        source_ref="sclass.knowledge.normalize:external_tool_trust",
        authority=authority,
        reasons=trust_outcome.reasons,
    )


def evaluate_all_knowledge_gates(
    *,
    workspace_root: pathlib.Path,
    pack_dir: pathlib.Path,
    trusted_publishers_path: Optional[pathlib.Path] = None,
    license_policy_path: Optional[pathlib.Path] = None,
    step_packs: Sequence[CompiledStepPackResult] = (),
    known_check_ids: AbstractSet[str] = KNOWN_CHECK_IDS,
    qualified_adapter_ids: AbstractSet[str] = frozenset(),
    qualification_records: Sequence[Mapping[str, Any]] = (),
    qualified_tool_identities: AbstractSet[tuple[str, str, str]] = frozenset(),
    revocation_records: Sequence[Mapping[str, Any]] = (),
    replaced: bool = False,
    decision_log_path: Optional[pathlib.Path | str] = None,
    policy_checks: Sequence[str] = (),
    policy_floors: Optional[Mapping[str, int]] = None,
    policy_source_missing: bool = False,
    org_overlay: Optional[Mapping[str, Any]] = None,
    project_overlay: Optional[Mapping[str, Any]] = None,
    external_source_doc: Optional[Mapping[str, Any]] = None,
    active_sessions: Optional[Sequence[Any]] = None,
    authority: Optional[RegistryAuthority] = None,
) -> Tuple[Dict[str, GateOutput], list[Dict[str, Any]], Dict[str, Any]]:
    """Resolve, verify, project, and evaluate all 12 Block 7 MUSTs for a pack + advisory egm-review."""
    pack = load_pack_manifest(pack_dir)
    sig_out = verify_pack_signature(pack, trusted_publishers_path=trusted_publishers_path)
    prov_out = verify_pack_provenance_and_license(pack, license_policy_path=license_policy_path)
    kver = get_kernel_baseline_version()
    lint_out = lint_knowledge_pack(
        pack,
        signature_outcome=sig_out,
        known_check_ids=known_check_ids,
        active_policy_floors=policy_floors,
        kernel_version=kver,
    )
    pack_checks = list(pack.manifest.get("check_refs", ())) if isinstance(pack.manifest, Mapping) else []
    pack_floors = pack.manifest.get("declared_floors") if isinstance(pack.manifest, Mapping) and isinstance(pack.manifest.get("declared_floors"), Mapping) else None
    resolution = resolve_knowledge_packs(
        policy_checks=policy_checks,
        policy_floors=policy_floors,
        selected_pack_checks=pack_checks,
        selected_pack_floors=pack_floors,
        org_overlay=org_overlay,
        project_overlay=project_overlay,
        known_check_ids=known_check_ids,
        policy_source_missing=policy_source_missing,
    )
    pb_res = verify_playbook_content(
        pack,
        known_check_ids=known_check_ids,
        qualified_adapter_ids=qualified_adapter_ids,
    )
    stack_res = verify_stack_pack_adapters(
        pack,
        qualified_adapter_ids=qualified_adapter_ids,
    )
    pack_id = str(pack.pack_id or "")
    version = str(pack.version or "")
    adapter_families = list(stack_res.declared_families)
    stack_ids = pack.manifest.get("supported_stack_ids") if isinstance(pack.manifest, Mapping) else None
    # FO5 G9: no "python-backend" fallback; unknown/missing stack_id => "" => MISSING
    stack_id = (
        stack_ids[0].strip()
        if isinstance(stack_ids, list) and stack_ids and type(stack_ids[0]) is str and stack_ids[0].strip()
        else ""
    )
    eff_log_path = pathlib.Path(decision_log_path) if decision_log_path is not None else default_decision_log_path(workspace_root)
    log_state = load_decision_log(eff_log_path)
    dec_activated, dec_revoked, log_rev_recs, dec_reasons = derive_pack_decision_state(
        log_state,
        pack_id=pack_id,
        version=version if version else None,
        manifest_bytes_digest=pack.manifest_bytes_digest,
        content_digest=pack.computed_content_digest,
        evidence_digest=pack.computed_evidence_digest,
        kernel_version=kver,
        stack_id=stack_id,
    )
    # FO5 G4: manifest trust_tier REVOKED or non-null revocation_ref feeds revocation records
    tt_raw = pack.manifest.get("trust_tier") if isinstance(pack.manifest, Mapping) else None
    rev_ref_raw = pack.manifest.get("revocation_ref") if isinstance(pack.manifest, Mapping) else None
    manifest_revoked = (tt_raw == "REVOKED") or (rev_ref_raw is not None)
    extra_rev = list(revocation_records) + list(log_rev_recs)
    if manifest_revoked:
        extra_rev.append({
            "pack_id": pack_id,
            "version": version,
            "effective": True,
            "source": "manifest",
            "revocation_ref": str(rev_ref_raw) if rev_ref_raw is not None else "trust_tier:REVOKED",
        })
    eff_rev_recs = tuple(extra_rev)
    eff_activated = dec_activated

    # FO5 G10: derive real evidence refs from pack files/digests; unevidenced fields stay UNVERIFIED
    real_known_digests: set[str] = {
        str(d) for d in (pack.computed_content_digest, pack.computed_evidence_digest, pack.manifest_bytes_digest)
        if type(d) is str and is_canonical_digest(d)
    }
    derived_ev_refs: Dict[str, str] = {}
    if type(pack.computed_content_digest) is str and is_canonical_digest(pack.computed_content_digest):
        derived_ev_refs["install_digest"] = pack.computed_content_digest
    if type(pack.manifest_bytes_digest) is str and is_canonical_digest(pack.manifest_bytes_digest):
        derived_ev_refs["record_digest"] = pack.manifest_bytes_digest
    if (pathlib.Path(pack_dir) / "provenance" / "license.json").is_file():
        derived_ev_refs["license_obligations"] = "provenance/license.json"
    if (pathlib.Path(pack_dir) / "provenance" / "source.json").is_file():
        derived_ev_refs["upstream_repository"] = "provenance/source.json"
    qual_rec = build_pack_qualification_record(pack_id=pack_id, version=version, evidence_refs=derived_ev_refs)
    scope_q, qual_rev_present = derive_activation_facts(
        pack_id=pack_id,
        version=version,
        kernel_version=kver,
        stack_id=stack_id,
        adapter_families=adapter_families,
        qualification_records=qualification_records,
        revocation_records=eff_rev_recs,
    )
    eff_rev_present = dec_revoked or qual_rev_present or manifest_revoked or (not log_state.valid)
    proj_state = project_pack_lifecycle(
        quarantined=lint_out.quarantined or (not pack.ok_schema),
        scope_qualified=scope_q,
        revoked=eff_rev_present,
        activated=eff_activated,
        replaced=replaced,
    )

    advisory_egm: AdvisoryPackVerdict = inspect_advisory_egm_pack(workspace_root)
    # SD-5 / FO5 G3: derive tool identity AND trust/qualification claims from PROVENANCE.json + MANIFEST.json
    egm_tool = ""
    egm_version = ""
    egm_claim_class = ""
    egm_ga_claims: list[bool] = []
    egm_base = pathlib.Path(workspace_root) / "packs" / "egm-review"
    for doc_name in ("MANIFEST.json", "PROVENANCE.json"):
        doc_path = egm_base / doc_name
        if not doc_path.is_file():
            continue
        try:
            egm_doc = strict_json_loads(doc_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValueError, TypeError):
            egm_doc = None
        if not isinstance(egm_doc, Mapping):
            continue
        if doc_name == "PROVENANCE.json":
            raw_name = egm_doc.get("pack_name")
            raw_commit = egm_doc.get("commit_sha")
            if type(raw_name) is str and raw_name.strip():
                egm_tool = raw_name.strip()
            if type(raw_commit) is str and raw_commit.strip():
                egm_version = raw_commit.strip()
        raw_qstat = egm_doc.get("qualification_status")
        raw_tlev = egm_doc.get("trust_level")
        raw_ga = egm_doc.get("gate_admissible")
        if type(raw_qstat) is str and raw_qstat.strip():
            if raw_qstat.strip().upper().startswith("QUALIFIED"):
                egm_claim_class = "QUALIFIED"
            elif not egm_claim_class:
                egm_claim_class = "L1_ADVISORY"
        if type(raw_tlev) is str and raw_tlev.strip():
            tl_up = raw_tlev.strip().upper()
            if not tl_up.startswith("L1"):
                egm_claim_class = tl_up
            elif not egm_claim_class:
                egm_claim_class = "L1_ADVISORY"
        if type(raw_ga) is bool:
            egm_ga_claims.append(raw_ga)

    ext_doc: Mapping[str, Any] = external_source_doc if external_source_doc is not None else {}
    norm_out = normalize_process_source(ext_doc, known_check_ids=known_check_ids)
    tool_trust = derive_external_tool_trust(
        tool=egm_tool,
        version=egm_version,
        digest=advisory_egm.manifest_digest if type(advisory_egm.manifest_digest) is str else "",
        claim_class=egm_claim_class,
        gate_admissible=any(egm_ga_claims),
        qualified_identities=qualified_tool_identities,
        manifest_valid=advisory_egm.manifest_valid,
    )

    pack_verdict = verify_and_resolve_pack(
        pack_dir,
        workspace_root=workspace_root,
        trusted_publishers_path=trusted_publishers_path,
        license_policy_path=license_policy_path,
        decision_log_path=eff_log_path,
        known_check_ids=known_check_ids,
        qualified_adapter_ids=qualified_adapter_ids,
        qualification_records=qualification_records,
        revocation_records=revocation_records,
        active_policy_floors=policy_floors,
        kernel_version=kver,
    )
    revoked_dig = pack.computed_content_digest if eff_rev_present else None

    pairs = [
        produce_pd_ch6_007_package_metadata(pack, sig_out, prov_out, authority=authority),
        produce_pd_ch6_008_precedence_and_conflicts(resolution, authority=authority),
        produce_pd_ch6_009_lifecycle_projection(authority=authority),
        produce_pd_ch6_010_quarantine_conditions(lint_out, playbook_result=pb_res, authority=authority),
        produce_pd_ch6_011_license_provenance_verification(prov_out, authority=authority),
        produce_pd_ch6_012_steppack_digest_pinning(step_packs, verdict=pack_verdict, active_sessions=active_sessions, authority=authority),
        produce_pd_ch6_013_stack_pack_adapters(stack_res, revoked_digest=revoked_dig, step_packs=step_packs, authority=authority),
        produce_pd_ch6_014_oss_qualification_record(
            qual_rec,
            step_packs=step_packs,
            pack_dir=pack_dir,
            workspace_root=workspace_root,
            known_digests=real_known_digests,
            authority=authority,
        ),
        produce_pd_ch6_003_pack_activation(
            pack_id=pack_id,
            version=version,
            kernel_version=kver,
            stack_id=stack_id,
            adapter_families=adapter_families,
            qualification_records=qualification_records,
            revocation_records=eff_rev_recs,
            authority=authority,
        ),
        produce_pd_ch6_006_playbook_content(pb_res, authority=authority),
        produce_pd_ch7_015_external_skill_normalization(norm_out, authority=authority),
        produce_pd_ch3_006_external_tool_candidate_trust(tool_trust, authority=authority),
    ]

    outputs: Dict[str, GateOutput] = {}
    records: list[Dict[str, Any]] = []
    for out, rec in pairs:
        outputs[out.must_id] = out
        records.append(rec)

    knowledge_section: Dict[str, Any] = {
        "packs": [
            {
                "pack_id": pack_id,
                "version": version,
                "content_digest": pack.computed_content_digest,
                "content_digest_matches": pack.content_digest_matches,
                "evidence_digest": pack.computed_evidence_digest,
                "evidence_digest_matches": pack.evidence_digest_matches,
                "manifest_bytes_digest": pack.manifest_bytes_digest,
                "signature_verdict": sig_out.verdict,
                "signature_valid": sig_out.valid,
                "publisher_key_ref": sig_out.publisher_key_ref,
                "license_verified": prov_out.license_verified,
                "provenance_verified": prov_out.provenance_verified,
                "public_url_only": prov_out.public_url_only,
                "quarantined": lint_out.quarantined,
                "lint_reasons": list(lint_out.reasons),
                "projection_state": proj_state,
                "trust_tier": pack.manifest.get("trust_tier") if isinstance(pack.manifest, Mapping) else None,
            }
        ],
        "resolution": {
            "resolution_digest": resolution.resolution_digest,
            "precedence_deterministic": resolution.precedence_deterministic,
            "lower_tier_removes_mandatory": resolution.lower_tier_removes_mandatory,
            "effective_checks": list(resolution.effective_checks),
            "rejected_conflicts": list(resolution.rejected_conflicts),
        },
        "advisory_packs": [
            {
                "pack_name": advisory_egm.pack_name,
                "manifest_digest": advisory_egm.manifest_digest,
                "manifest_valid": advisory_egm.manifest_valid,
                "verified_files": advisory_egm.verified_files,
                "total_files": advisory_egm.total_files,
                "provenance_record_present": advisory_egm.provenance_record_present,
                "licence_record_present": advisory_egm.licence_record_present,
                "license_id": advisory_egm.license_id,
                "trust_level": advisory_egm.trust_level,
                "qualification_status": advisory_egm.qualification_status,
                "reasons": list(advisory_egm.reasons),
            }
        ],
    }
    knowledge_section["decision_log"] = {
        "valid": log_state.valid,
        "head_digest": log_state.head_digest,
        "record_count": len(log_state.records),
        "records": [dict(r) for r in log_state.records],
        "reasons": list(log_state.reasons) + list(dec_reasons),
    }
    return outputs, records, knowledge_section
