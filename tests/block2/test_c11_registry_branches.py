"""Targeted unit tests closing C11 branch gaps in sclass.product.registry and guidance producers."""
from __future__ import annotations

import pathlib
import time

import pytest

import sclass_semantics_v6_0_1 as S
from sclass.guidance.producers import produce_pd_ch4_007
from sclass.guidance.provenance import resolve_state_binding_provenance
from sclass.product.gate import GateState
from sclass.product.registry import (
    REGISTRY_AUTHORITY_SCOPE,
    RegistryAuthority,
    RegistryAuthorityAttestation,
    evaluate_phase_aggregate_gate,
    find_zero_digest_evidence_path,
    load_zero_digest_exemptions_set,
    release_verdict,
)
from tests.block5.test_c0_provenance import _make_canonical_state
from tests.helpers.qualification_helpers import test_only_registry_authority


def test_registry_authority_validation_errors_and_attestation_checks() -> None:
    """Cover RegistryAuthority.__init__ fail-closed validation checks."""
    with pytest.raises(PermissionError, match="RegistryAuthorityAttestation"):
        RegistryAuthority("not-an-attestation")  # type: ignore[arg-type]

    sig = S.SignatureBlock("ed25519", "key-1", "root-1", "c1", b"\x01" * 64)
    now = time.time_ns()

    with pytest.raises(PermissionError, match="scope"):
        RegistryAuthority(
            RegistryAuthorityAttestation(
                issuer_key_id="key-1",
                trust_root="root-1",
                scope="wrong-scope",
                nonce="n1",
                issued_at_ns=now - 10,
                expires_at_ns=now + 10_000_000_000,
                signature=sig,
            )
        )

    with pytest.raises(PermissionError, match="Malformed"):
        RegistryAuthority(
            RegistryAuthorityAttestation(
                issuer_key_id="key-1",
                trust_root="root-1",
                scope=REGISTRY_AUTHORITY_SCOPE,
                nonce="",
                issued_at_ns=now - 10,
                expires_at_ns=now + 10_000_000_000,
                signature=sig,
            )
        )

    with pytest.raises(PermissionError, match="SignatureBlock"):
        RegistryAuthority(
            RegistryAuthorityAttestation(
                issuer_key_id="key-1",
                trust_root="root-1",
                scope=REGISTRY_AUTHORITY_SCOPE,
                nonce="n1",
                issued_at_ns=now - 10,
                expires_at_ns=now + 10_000_000_000,
                signature="bad-sig",  # type: ignore[arg-type]
            )
        )

    with pytest.raises(PermissionError, match="mismatch"):
        RegistryAuthority(
            RegistryAuthorityAttestation(
                issuer_key_id="other-key",
                trust_root="root-1",
                scope=REGISTRY_AUTHORITY_SCOPE,
                nonce="n1",
                issued_at_ns=now - 10,
                expires_at_ns=now + 10_000_000_000,
                signature=sig,
            )
        )


def test_registry_exemptions_sets_release_verdict_and_phase_aggregate_edges(tmp_path: pathlib.Path) -> None:
    """Cover exemptions CSV loader, set zero-digest scanning, release_verdict edges, and aggregate errors."""
    assert load_zero_digest_exemptions_set(tmp_path / "absent.csv") == frozenset()

    csv_file = tmp_path / "exemptions.csv"
    csv_file.write_text("must_id,path\nPD-CH1-001,a.b\n,\n", encoding="utf-8")
    loaded = load_zero_digest_exemptions_set(csv_file)
    assert ("PD-CH1-001", "a.b") in loaded

    assert find_zero_digest_evidence_path({"items": frozenset({"0" * 64})}) == "items[0]"
    assert find_zero_digest_evidence_path({"items": frozenset({"sha256:" + "a" * 64})}) is None

    reg_auth = test_only_registry_authority()
    rv_bad = release_verdict(None, authority=reg_auth, required=("PD-CH1-001",))  # type: ignore[arg-type]
    assert rv_bad.verdict == "BLOCKED"

    rv_blocked = release_verdict(
        {"PD-CH2-032": {"tasks": [{"task_id": "T1", "declared_write_set": None}]}},
        authority=reg_auth,
        required=("PD-CH2-032",),
    )
    assert rv_blocked.verdict == "BLOCKED_ON_HUMAN"

    assert evaluate_phase_aggregate_gate("UNKNOWN_PHASE", {}, authority=reg_auth).state == GateState.MISSING
    assert evaluate_phase_aggregate_gate("P0A", "bad", authority=reg_auth).state == GateState.MISSING  # type: ignore[arg-type]


def test_guidance_produce_pd_ch4_007_nonempty_digests_on_failure() -> None:
    """Cover produce_pd_ch4_007 branch when verdict != SATISFIED, ok=True, and pinned_guidance_digests is non-empty."""
    reg_auth = test_only_registry_authority()
    state, lineage = _make_canonical_state("ws-ch4-007-branch")
    prov = resolve_state_binding_provenance(state, execution_generation=1, governing_budget_lineage_id=lineage.lineage_id)
    assert prov.binding is not None
    # Non-empty pinned_guidance_digests carrying a zero-digest fails registry evaluate while ok=True
    out = produce_pd_ch4_007(
        phase="P5",
        task_ref="TASK-10",
        provenance=prov,
        pinned_skills=("SK-1",),
        context_budget_bytes=4096,
        spec_anchor_digest=str(prov.binding.target_snapshot_digest),
        pinned_guidance_digests=("sha256:" + "0" * 64,),
        registry_authority=reg_auth,
    )
    assert out.state == GateState.MISSING
