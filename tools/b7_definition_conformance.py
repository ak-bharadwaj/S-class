#!/usr/bin/env python3
"""Generate docs/block7/DEFINITION-CONFORMANCE-12.csv (7e-6, L26, SD-7)."""
from __future__ import annotations

import csv
import pathlib

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
GROUNDING = REPO_ROOT / "tools/b7_musts_grounding.csv"
OUT_CSV = REPO_ROOT / "docs/block7/DEFINITION-CONFORMANCE-12.csv"

CONFORMANCE_SPECS = {
    "PD-CH3-006": (
        "tool_identity, qualification_recorded, claimed_authoritative",
        "sclass.knowledge.normalize:derive_external_tool_trust",
        "sclass.lifecycle.knowledge_gates:produce_pd_ch3_006_external_tool_candidate_trust",
        "REAL: packs/egm-review/PROVENANCE.json (tool/version/commit) + qualification registry on disk",
        "PASS",
    ),
    "PD-CH6-003": (
        "scope_specific_qualification, effective_revocation_present",
        "sclass.knowledge.qualification:derive_activation_facts",
        "sclass.lifecycle.knowledge_gates:produce_pd_ch6_003_pack_activation",
        "REAL: <workspace>/.sclass/knowledge/decisions.jsonl (append-only hash-chained log via decisions.py) + qualification record file (when passed; None/empty in tracked production -> MISSING)",
        "PASS",
    ),
    "PD-CH6-006": (
        "P0..P11 checklists, adapter families, unqualified_adapter_claimed_usable",
        "sclass.knowledge.playbook:verify_playbook_content",
        "sclass.lifecycle.knowledge_gates:produce_pd_ch6_006_playbook_content",
        "REAL: <pack>/content/checks.json loaded with _try_load_checks_document (<=2 MiB, <=10k refs) + adapter_registry on disk",
        "PASS",
    ),
    "PD-CH6-007": (
        "closed_schema, content_digest, evidence_digest, provenance, license_reference, declared_capability_set, signature_binding",
        "sclass.knowledge.manifest:load_pack_manifest + digest + trust + provenance",
        "sclass.lifecycle.knowledge_gates:produce_pd_ch6_007_package_metadata",
        "REAL: <pack>/pack.json + raw bytes of <pack>/content/** + raw bytes of <pack>/** (excl. pack.json, content/**, PACK-SIGNATURE-PENDING.md) + product/knowledge/TRUSTED-PUBLISHERS.json + product/knowledge/LICENSE-POLICY.json",
        "PASS",
    ),
    "PD-CH6-008": (
        "precedence Policy->pack->org->project->defaults, lower_tier_removes_mandatory",
        "sclass.knowledge.resolve:resolve_knowledge_packs",
        "sclass.lifecycle.knowledge_gates:produce_pd_ch6_008_precedence_and_conflicts",
        "REAL: <pack>/pack.json + <workspace>/.sclass/overlays/* (shuffled determinism re-run)",
        "PASS",
    ),
    "PD-CH6-009": (
        "is_evidence_projection, independent_state_machine (pure projection, no enum SM)",
        "sclass.knowledge.projection:verify_projection_purity",
        "sclass.lifecycle.knowledge_gates:produce_pd_ch6_009_lifecycle_projection",
        "REAL: AST self-scan of src/sclass/knowledge/projection.py + fixed sample (limit recorded as DEBT-32)",
        "PASS",
    ),
    "PD-CH6-010": (
        "unknown_checks, weakened_floors, invalid_signature, unsupported_compatibility, quarantined",
        "sclass.knowledge.lint:lint_knowledge_pack",
        "sclass.lifecycle.knowledge_gates:produce_pd_ch6_010_quarantine_conditions",
        "REAL: manifest + content_digest + evidence_digest + trust verdict + CHECK_REGISTRY + F4 floor tables + sclass.version",
        "PASS",
    ),
    "PD-CH6-011": (
        "license_verified, provenance_verified, public_url_only",
        "sclass.knowledge.provenance:verify_pack_provenance_and_license",
        "sclass.lifecycle.knowledge_gates:produce_pd_ch6_011_license_provenance_verification",
        "REAL: <pack>/LICENSE + <pack>/provenance/*.json (exact sha256 against real pack file bytes & full content/ coverage) + product/knowledge/LICENSE-POLICY.json",
        "PASS",
    ),
    "PD-CH6-012": (
        "in_flight, content_digest_pinned, compiler_digest_pinned",
        "sclass.guidance.steppack:CompiledStepPackResult",
        "sclass.lifecycle.knowledge_gates:produce_pd_ch6_012_steppack_digest_pinning",
        "REAL: compiled StepPack bytes/digests from guidance/steppack.py + verify_and_resolve_pack() reading pack files & decisions.jsonl (no caller-supplied revoked/trusted booleans)",
        "PASS",
    ),
    "PD-CH6-013": (
        "adapter_capability_families, explicitly_blocked_checks (property & mutation-calibration blocked)",
        "sclass.knowledge.playbook:verify_stack_pack_adapters",
        "sclass.lifecycle.knowledge_gates:produce_pd_ch6_013_stack_pack_adapters",
        "REAL: <pack>/content/checks.json + src/sclass/qualification/adapters/ + product/qualification/qualified_adapters.json",
        "PASS",
    ),
    "PD-CH6-014": (
        "16 OSS_QUALIFICATION_FIELDS, UNVERIFIED until independent evidence, unsupported_verified_claims",
        "sclass.knowledge.qualification:build_pack_qualification_record",
        "sclass.lifecycle.knowledge_gates:produce_pd_ch6_014_oss_qualification_record",
        "REAL: pack manifest/provenance/lint records read from disk (caller may supply optional qualification record envelope only in rehearsal)",
        "PASS",
    ),
    "PD-CH7-015": (
        "normalized_into_sclass_owned_checks, creates_alternate_lifecycle_or_loop",
        "sclass.knowledge.normalize:normalize_process_source",
        "sclass.lifecycle.knowledge_gates:produce_pd_ch7_015_external_skill_normalization",
        "REAL: normalized process-source input checked against CHECK_REGISTRY & forbidden lifecycle constructs",
        "PASS",
    ),
}


def main() -> int:
    rows = list(csv.DictReader(GROUNDING.open(encoding="utf-8")))
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    with OUT_CSV.open("w", encoding="utf-8", newline="\n") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["must_id", "wi", "evaluator", "master_tokens", "derivation_owner", "producer", "input_source", "status"])
        for r in rows:
            mid = r["must_id"]
            tokens, owner, prod, input_src, status = CONFORMANCE_SPECS[mid]
            w.writerow([mid, r["wi"], f"{r['module']}:{r['function']}", tokens, owner, prod, input_src, status])
    print(f"WROTE {OUT_CSV} rows={len(rows)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
