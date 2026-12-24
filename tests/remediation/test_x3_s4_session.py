"""X3 Session S4 kill-tests for src/sclass/mcp/wire/session.py."""
from __future__ import annotations

import hashlib
import pathlib
from dataclasses import FrozenInstanceError, replace

import pytest

from sclass.config.canonical import canonical_json_bytes
from sclass.guidance.provenance import resolve_state_binding_provenance
from sclass.mcp.wire.session import (
    ALLOWED_TRANSPORT_METADATA_KEYS,
    TRANSPORT_AUTHORITY_CLAIM_KEYS,
    SessionBindingRecord,
    SessionRegistry,
    detect_transport_authority_claim,
)
from tests.block5.test_c0_provenance import _make_canonical_state

EXPECTED_AUTHORITY_KEYS = frozenset(
    {
        "phase_status",
        "approved",
        "approval",
        "is_approved",
        "authoritative",
        "is_authoritative",
        "canonical_authority",
        "canonical_approval",
        "canonical_phase_status",
        "authority_override",
        "transport_claims_canonical_authority",
        "state_binding_override",
        "phase_override",
        "binding_override",
        "approval_override",
        "decision_override",
        "role_override",
        "bypass_gate",
        "skip_gate",
        "override_gate",
        "force_satisfied",
        "mark_satisfied",
        "grant_approval",
        "trusted",
        "verified",
    }
)

EXPECTED_ALLOWED_TRANSPORT_KEYS = frozenset(
    {
        "transport_session_uuid",
        "client_name",
        "client_version",
        "ide_name",
        "ide_version",
        "request_timestamp_hint",
        "trace_id",
        "correlation_id",
    }
)


def test_authority_and_allowed_metadata_key_sets_exact() -> None:
    assert TRANSPORT_AUTHORITY_CLAIM_KEYS == EXPECTED_AUTHORITY_KEYS
    assert ALLOWED_TRANSPORT_METADATA_KEYS == EXPECTED_ALLOWED_TRANSPORT_KEYS


@pytest.mark.parametrize("key", sorted(EXPECTED_AUTHORITY_KEYS))
def test_every_authority_claim_key_rejected(key: str) -> None:
    msg = detect_transport_authority_claim({key: True})
    assert msg == f"Transport metadata key {key!r} cannot claim canonical authority"
    # Mixed case + surrounding whitespace normalized
    noisy = f"  {key.upper()}  "
    msg_noisy = detect_transport_authority_claim({noisy: 1})
    assert msg_noisy == f"Transport metadata key {noisy!r} cannot claim canonical authority"


@pytest.mark.parametrize("key", sorted(EXPECTED_ALLOWED_TRANSPORT_KEYS))
def test_every_allowed_transport_metadata_key_accepted(key: str) -> None:
    assert detect_transport_authority_claim({key: "val"}, allow_only_transport_keys=True) is None


def test_unlisted_key_fail_closed_and_nested_list_tuple_detection() -> None:
    # Default allow_only_transport_keys=False permits arbitrary benign keys
    assert detect_transport_authority_claim({"benign_custom": 123}) is None
    # allow_only_transport_keys=True rejects unlisted keys with exact message
    assert (
        detect_transport_authority_claim({"benign_custom": 123}, allow_only_transport_keys=True)
        == "Unlisted transport metadata key 'benign_custom' rejected fail-closed"
    )
    # Nested dict inside dict, list, and tuple
    assert (
        detect_transport_authority_claim({"outer": {"inner": {"approved": True}}})
        == "Transport metadata key 'approved' cannot claim canonical authority"
    )
    assert (
        detect_transport_authority_claim([{"ok": 1}, {"bypass_gate": True}])
        == "Transport metadata key 'bypass_gate' cannot claim canonical authority"
    )
    assert (
        detect_transport_authority_claim(({"ok": 1}, [{"skip_gate": True}]))
        == "Transport metadata key 'skip_gate' cannot claim canonical authority"
    )
    # Nested dict inside allowed key with unlisted key only fails authority keys (not allowlist)
    assert (
        detect_transport_authority_claim({"client_name": {"nested_ok": 1}}, allow_only_transport_keys=True) is None
    )
    assert (
        detect_transport_authority_claim({"client_name": {"trusted": True}}, allow_only_transport_keys=True)
        == "Transport metadata key 'trusted' cannot claim canonical authority"
    )
    # Non-mapping, non-sequence scalar returns None
    assert detect_transport_authority_claim("plain") is None
    assert detect_transport_authority_claim(42) is None
    assert detect_transport_authority_claim(None) is None


def test_session_binding_record_to_bindings_dict() -> None:
    rec = SessionBindingRecord(
        session_binding_ref="sb-session-" + "a" * 32,
        principal_ref="human:alice",
        task_ref="TASK-1",
        target_snapshot_ref="snap-1",
        canonical_revision="rev1@wg1",
        state_binding_digest="sha256:" + "c" * 64,
        pinned_skill_digests=("sha256:" + "1" * 64,),
        pinned_pack_digests=("sha256:" + "2" * 64,),
        requested_capabilities=("guidance.read",),
        transport_session_uuid="uuid-1",
    )
    assert rec.to_bindings_dict() == {
        "task_id": "TASK-1",
        "target_snapshot": "snap-1",
        "canonical_revision": "rev1@wg1",
        "pinned_skill_digests": ["sha256:" + "1" * 64],
        "pinned_pack_digests": ["sha256:" + "2" * 64],
    }
    with pytest.raises(FrozenInstanceError):
        rec.task_ref = "MUTATED"  # type: ignore[misc]


def test_session_registry_open_validation_and_get(tmp_path: pathlib.Path) -> None:
    (tmp_path / "mod.py").write_text("x = 1\n", encoding="utf-8")
    state, lineage = _make_canonical_state(tmp_path, ws_id="ws-s4")
    prov = resolve_state_binding_provenance(
        state, execution_generation=1, governing_budget_lineage_id=lineage.lineage_id
    )
    assert prov.status == "SOURCED"
    assert prov.binding is not None and prov.binding_digest is not None

    skill_dig = ("sha256:" + "1" * 64,)
    pack_dig = ("sha256:" + "2" * 64,)
    reg = SessionRegistry()

    # Blocked provenance (status != SOURCED)
    prov_blocked = replace(prov, status="BLOCKED", reason_code="MISSING_BINDING")
    with pytest.raises(ValueError, match="Cannot bind session when StateBinding provenance is BLOCKED: MISSING_BINDING"):
        reg.open_session(
            principal_ref="human:a",
            task_ref="T1",
            target_snapshot_ref="snap-1",
            requested_capabilities=("guidance.read",),
            provenance=prov_blocked,
            pinned_skill_digests=skill_dig,
            pinned_pack_digests=pack_dig,
        )

    # SOURCED status but binding=None
    prov_no_binding = replace(prov, binding=None)
    with pytest.raises(ValueError, match="Cannot bind session when StateBinding provenance is BLOCKED"):
        reg.open_session(
            principal_ref="human:a",
            task_ref="T1",
            target_snapshot_ref="snap-1",
            requested_capabilities=("guidance.read",),
            provenance=prov_no_binding,
            pinned_skill_digests=skill_dig,
            pinned_pack_digests=pack_dig,
        )

    # SOURCED status but binding_digest=None
    prov_no_dig = replace(prov, binding_digest=None)
    with pytest.raises(ValueError, match="Cannot bind session when StateBinding provenance is BLOCKED"):
        reg.open_session(
            principal_ref="human:a",
            task_ref="T1",
            target_snapshot_ref="snap-1",
            requested_capabilities=("guidance.read",),
            provenance=prov_no_dig,
            pinned_skill_digests=skill_dig,
            pinned_pack_digests=pack_dig,
        )

    # Empty pinned_skill_digests or pinned_pack_digests
    with pytest.raises(ValueError, match="pinned_skill_digests and pinned_pack_digests must be non-empty"):
        reg.open_session(
            principal_ref="human:a",
            task_ref="T1",
            target_snapshot_ref="snap-1",
            requested_capabilities=("guidance.read",),
            provenance=prov,
            pinned_skill_digests=(),
            pinned_pack_digests=pack_dig,
        )
    with pytest.raises(ValueError, match="pinned_skill_digests and pinned_pack_digests must be non-empty"):
        reg.open_session(
            principal_ref="human:a",
            task_ref="T1",
            target_snapshot_ref="snap-1",
            requested_capabilities=("guidance.read",),
            provenance=prov,
            pinned_skill_digests=skill_dig,
            pinned_pack_digests=(),
        )

    # Zero target_snapshot_ref
    with pytest.raises(ValueError, match="target_snapshot_ref must not be a zero digest"):
        reg.open_session(
            principal_ref="human:a",
            task_ref="T1",
            target_snapshot_ref="sha256:" + "0" * 64,
            requested_capabilities=("guidance.read",),
            provenance=prov,
            pinned_skill_digests=skill_dig,
            pinned_pack_digests=pack_dig,
        )

    # Invalid / zero / uppercase pinned digest in skills or packs
    for bad in ("sha256:" + "0" * 64, "sha256:" + "A" * 64, "not-a-digest"):
        with pytest.raises(ValueError, match="Pinned digest must be canonical non-zero lowercase sha256"):
            reg.open_session(
                principal_ref="human:a",
                task_ref="T1",
                target_snapshot_ref="snap-1",
                requested_capabilities=("guidance.read",),
                provenance=prov,
                pinned_skill_digests=(bad,),
                pinned_pack_digests=pack_dig,
            )
        with pytest.raises(ValueError, match="Pinned digest must be canonical non-zero lowercase sha256"):
            reg.open_session(
                principal_ref="human:a",
                task_ref="T1",
                target_snapshot_ref="snap-1",
                requested_capabilities=("guidance.read",),
                provenance=prov,
                pinned_skill_digests=skill_dig,
                pinned_pack_digests=(bad,),
            )

    # Valid session open + exact deterministic session_binding_ref + get hit/miss
    rec = reg.open_session(
        principal_ref="human:a",
        task_ref="T1",
        target_snapshot_ref=state.workspace_snapshot_id,
        requested_capabilities=("guidance.read",),
        provenance=prov,
        pinned_skill_digests=skill_dig,
        pinned_pack_digests=pack_dig,
        transport_session_uuid="ext-uuid-1",
    )
    canonical_rev = f"{prov.binding.objective_revision}@{prov.binding.workgraph_revision}"
    expected_seed = canonical_json_bytes(
        {
            "canonical_revision": canonical_rev,
            "pinned_pack_digests": list(pack_dig),
            "pinned_skill_digests": list(skill_dig),
            "principal_ref": "human:a",
            "state_binding_digest": str(prov.binding_digest),
            "target_snapshot_ref": state.workspace_snapshot_id,
            "task_ref": "T1",
        }
    )
    expected_ref = f"sb-session-{hashlib.sha256(expected_seed).hexdigest()[:32]}"
    assert rec.session_binding_ref == expected_ref
    assert rec.canonical_revision == canonical_rev
    assert rec.transport_session_uuid == "ext-uuid-1"
    assert reg.get(expected_ref) == rec
    assert reg.get("sb-session-missing") is None
