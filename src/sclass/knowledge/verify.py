"""Single shared knowledge-pack verifier and resolver (SD-3 / B7-R17).

Used identically by ``SClassMCPServer``, ``sclass pack list|verify``, and ``run_t0_product_flow``.
Zero imports from ``sclass.product`` or ``sclass.lifecycle``.
"""
from __future__ import annotations

from dataclasses import dataclass
import pathlib
from typing import AbstractSet, Any, Mapping, Optional, Sequence

from sclass.knowledge.decisions import (
    DecisionLogState,
    default_decision_log_path,
    derive_pack_decision_state,
    load_decision_log,
)
from sclass.knowledge.lint import LintOutcome, get_kernel_baseline_version, lint_knowledge_pack
from sclass.knowledge.manifest import LoadedPack, load_pack_manifest
from sclass.knowledge.playbook import (
    PlaybookCheckResult,
    StackPackCheckResult,
    verify_playbook_content,
    verify_stack_pack_adapters,
)
from sclass.knowledge.projection import project_pack_lifecycle
from sclass.knowledge.provenance import ProvenanceLicenseOutcome, verify_pack_provenance_and_license
from sclass.knowledge.qualification import derive_activation_facts
from sclass.knowledge.trust import SignatureVerificationOutcome, verify_pack_signature


@dataclass(frozen=True)
class VerifiedPackVerdict:
    """Complete derived verification + decision-log projection for one pack."""

    pack: LoadedPack
    signature: SignatureVerificationOutcome
    provenance: ProvenanceLicenseOutcome
    lint: LintOutcome
    playbook: PlaybookCheckResult
    stack_pack: StackPackCheckResult
    decision_log: DecisionLogState
    activated: bool
    revoked: bool
    scope_qualified: bool
    revocation_records: tuple[dict[str, Any], ...]
    projection_state: str
    resolution_status: str  # RESOLVED | UNSIGNED_CANDIDATE | QUARANTINED | INVALID | REVOKED
    trusted: bool
    skill_digests: tuple[str, ...]
    pack_digests: tuple[str, ...]
    reasons: tuple[str, ...]

    def to_pin_dict(self) -> dict[str, Any]:
        """Return resolver payload consumed by ``MCPWireRouter._resolve_current_pins``."""
        return {
            "skill_digests": self.skill_digests,
            "pack_digests": self.pack_digests,
            "resolution_status": self.resolution_status,
            "projection_state": self.projection_state,
            "trusted": self.trusted,
            "revoked": self.revoked,
            "decision_log_valid": self.decision_log.valid,
            "decision_log_head": self.decision_log.head_digest,
            "reasons": self.reasons,
        }


def verify_and_resolve_pack(
    pack_dir: pathlib.Path | str,
    *,
    workspace_root: Optional[pathlib.Path | str] = None,
    trusted_publishers_path: Optional[pathlib.Path | str] = None,
    license_policy_path: Optional[pathlib.Path | str] = None,
    decision_log_path: Optional[pathlib.Path | str] = None,
    known_check_ids: AbstractSet[str] = frozenset(),
    qualified_adapter_ids: AbstractSet[str] = frozenset(),
    qualification_records: Sequence[Mapping[str, Any]] = (),
    revocation_records: Sequence[Mapping[str, Any]] = (),
    active_policy_floors: Optional[Mapping[str, int]] = None,
    kernel_version: Optional[str] = None,
) -> VerifiedPackVerdict:
    """Single owner performing full pack verification + decision-log projection (B7-R17)."""
    pdir = pathlib.Path(pack_dir)
    pack = load_pack_manifest(pdir)
    sig = verify_pack_signature(pack, trusted_publishers_path=trusted_publishers_path)
    prov = verify_pack_provenance_and_license(pack, license_policy_path=license_policy_path)
    kver = get_kernel_baseline_version() if kernel_version is None else kernel_version
    lint_out = lint_knowledge_pack(
        pack,
        signature_outcome=sig,
        known_check_ids=known_check_ids,
        active_policy_floors=active_policy_floors,
        kernel_version=kver,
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

    if decision_log_path is not None:
        eff_log_path = pathlib.Path(decision_log_path)
    elif workspace_root is not None:
        eff_log_path = default_decision_log_path(workspace_root)
    else:
        eff_log_path = pdir.parent.parent / ".sclass" / "knowledge" / "decisions.jsonl"

    log_state = load_decision_log(eff_log_path)
    pack_id = str(pack.pack_id or pdir.name)
    version = str(pack.version or "")
    stack_ids = pack.manifest.get("supported_stack_ids") if isinstance(pack.manifest, Mapping) else None
    # FO5 G9: no "python-backend" fallback; unknown/missing stack_id => "" => MISSING
    stack_id = (
        stack_ids[0].strip()
        if isinstance(stack_ids, list) and stack_ids and type(stack_ids[0]) is str and stack_ids[0].strip()
        else ""
    )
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
    # FO5 G4: manifest trust_tier in {REVOKED, QUARANTINED} or non-null revocation_ref
    tt_raw = pack.manifest.get("trust_tier") if isinstance(pack.manifest, Mapping) else None
    rev_ref_raw = pack.manifest.get("revocation_ref") if isinstance(pack.manifest, Mapping) else None
    manifest_revoked = (tt_raw == "REVOKED") or (rev_ref_raw is not None)
    eff_rev_recs = list(revocation_records) + list(log_rev_recs)
    if manifest_revoked:
        eff_rev_recs.append({
            "pack_id": pack_id,
            "version": version,
            "effective": True,
            "source": "manifest",
            "revocation_ref": str(rev_ref_raw) if rev_ref_raw is not None else "trust_tier:REVOKED",
        })
    log_rev_recs = tuple(eff_rev_recs)
    qual_scope, qual_rev = derive_activation_facts(
        pack_id=pack_id,
        version=version,
        kernel_version=kver,
        stack_id=stack_id,
        adapter_families=list(stack_res.declared_families),
        qualification_records=qualification_records,
        revocation_records=log_rev_recs,
    )
    eff_revoked = dec_revoked or qual_rev or manifest_revoked or (not log_state.valid)
    proj_state = project_pack_lifecycle(
        quarantined=lint_out.quarantined or (not pack.ok_schema),
        scope_qualified=qual_scope,
        revoked=eff_revoked,
        activated=dec_activated,
        replaced=False,
    )

    reasons: list[str] = list(pack.errors)
    if not sig.valid:
        reasons.append(sig.verdict)
    reasons.extend(prov.reasons)
    reasons.extend(lint_out.reasons)
    reasons.extend(dec_reasons)
    # Deduplicate while preserving order
    dedup_reasons = tuple(dict.fromkeys(reasons))

    if eff_revoked:
        status = "REVOKED"
    elif (not pack.ok_schema) or (not pack.content_digest_matches) or (not pack.evidence_digest_matches):
        status = "INVALID"
    elif any(
        r.startswith(("third_party_license_not_allowed:", "third_party_material_invalid:"))
        for r in prov.reasons
    ):
        status = "QUARANTINED"
    elif (not prov.license_verified) or (not prov.provenance_verified) or prov.public_url_only:
        status = "INVALID"
    elif any(r != "signature_missing" for r in lint_out.reasons) or (not pb_res.valid):
        status = "QUARANTINED"
    elif sig.verdict == "signature_missing" and bool(lint_out.reasons) and all(r == "signature_missing" for r in lint_out.reasons):
        status = "UNSIGNED_CANDIDATE"
    elif lint_out.quarantined:
        status = "QUARANTINED"
    elif sig.valid and prov.license_verified and prov.provenance_verified and not lint_out.quarantined:
        status = "RESOLVED"
    else:
        status = "QUARANTINED"

    trusted = (status == "RESOLVED")
    if status in ("INVALID", "REVOKED"):
        skill_digs: tuple[str, ...] = ()
        pack_digs: tuple[str, ...] = ()
    else:
        skill_digs = (pack.computed_content_digest,) if pack.computed_content_digest else ()
        pack_digs = (pack.manifest_bytes_digest,) if pack.manifest_bytes_digest else ()

    return VerifiedPackVerdict(
        pack=pack,
        signature=sig,
        provenance=prov,
        lint=lint_out,
        playbook=pb_res,
        stack_pack=stack_res,
        decision_log=log_state,
        activated=dec_activated,
        revoked=eff_revoked,
        scope_qualified=qual_scope,
        revocation_records=log_rev_recs,
        projection_state=proj_state,
        resolution_status=status,
        trusted=trusted,
        skill_digests=skill_digs,
        pack_digests=pack_digs,
        reasons=dedup_reasons,
    )
