"""Component 5: Golden Vertical Slice (§12)."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[2] / "20-RUNTIME"))
sys.path.insert(0, str(Path(__file__).parents[2] / "10-CONFORMANCE"))
sys.path.insert(0, str(Path(__file__).parents[2] / "src"))

import sclass_semantics_v6_0_1 as sem

from sclass.client import SClassClient, StateBindingRefusalError
from tests.helpers.client_helpers import submit_signed_test_intent
from tests.helpers.test_boundary import TestOnlyUnsandboxedBoundary


def test_golden_vertical_slice_end_to_end(tmp_path):
    # Setup authority DB
    db_path = str(tmp_path / "sclass.sqlite")
    client = SClassClient.connect(db_path)
    workspace = "default"

    # Step 1: Compile intent and submit (must fail without ApprovalRecord, succeed with signed authority)
    intent = "Implement a TokenBucketRateLimiter with tests and type annotations"
    with pytest.raises(PermissionError, match="ApprovalRecord"):
        client.compile_and_submit_intent(intent, workspace)
    submit_signed_test_intent(client, intent, workspace)

    # Step 2: Run autonomous cycle (execute implementation node)
    # Under Path 2 disposition (E-SEM-1 A6), callers must provide authentic StateBinding.
    # Without authentic attestation, run_autonomous_cycle must fail closed before creating
    # any WorkProposal, execution lease, authorization claim, digest, or synthetic evidence object.
    seq_before = client.store.head(workspace).sequence
    state_before = client.get_state(workspace)
    with pytest.raises(PermissionError) as exc_info:
        client.run_autonomous_cycle(workspace, str(tmp_path), boundary=TestOnlyUnsandboxedBoundary(tmp_path))

    # Assert exact structured refusal attributes
    assert isinstance(exc_info.value, StateBindingRefusalError)
    assert exc_info.value.reason_code == "MISSING_AUTHENTIC_STATE_BINDING"
    assert "Authentic StateBinding" in str(exc_info.value)
    assert exc_info.value.missing_items == [
        "state_binding",
        "request_content_digest",
        "context_digest",
    ]

    # Verify no proposal, lease, or execution state was mutated before refusal
    state_after = client.get_state(workspace)
    assert client.store.head(workspace).sequence == seq_before
    assert state_after.leases == state_before.leases
    assert state_after.execution_intents == state_before.execution_intents
    assert state_after.execution_outcomes == state_before.execution_outcomes
    assert state_after.assessments == state_before.assessments

    # Verify no uncommitted mutations were staged or executed to workspace
    assert not (tmp_path / "src").exists()

    client.close()


def test_golden_vertical_slice_arbitrary_component(tmp_path):
    """Verify autonomous pipeline operates cleanly on non-rate-limiter components without hardcoding."""
    db_path = str(tmp_path / "sclass_lru.sqlite")
    client = SClassClient.connect(db_path)
    workspace = "default"

    # Step 1: Compile arbitrary intent and submit
    intent = "Implement an LRUCache with storage and eviction operations"
    submit_signed_test_intent(client, intent, workspace)

    # Step 2: Run autonomous cycle
    # Under Path 2 disposition (E-SEM-1 A6), autonomous execution must fail closed
    # without authentic StateBinding attestation.
    seq_before = client.store.head(workspace).sequence
    state_before = client.get_state(workspace)
    with pytest.raises(PermissionError) as exc_info:
        client.run_autonomous_cycle(workspace, str(tmp_path), boundary=TestOnlyUnsandboxedBoundary(tmp_path))

    # Assert exact structured refusal attributes
    assert isinstance(exc_info.value, StateBindingRefusalError)
    assert exc_info.value.reason_code == "MISSING_AUTHENTIC_STATE_BINDING"
    assert "Authentic StateBinding" in str(exc_info.value)
    assert exc_info.value.missing_items == [
        "state_binding",
        "request_content_digest",
        "context_digest",
    ]

    # Verify no proposal, lease, or execution state was mutated before refusal
    state_after = client.get_state(workspace)
    assert client.store.head(workspace).sequence == seq_before
    assert state_after.leases == state_before.leases
    assert state_after.execution_intents == state_before.execution_intents
    assert state_after.execution_outcomes == state_before.execution_outcomes
    assert state_after.assessments == state_before.assessments

    # Verify no uncommitted mutations were staged or executed to workspace
    assert not (tmp_path / "src").exists()

    client.close()


def test_golden_vertical_slice_refuses_malformed_and_fabricated_attestation(tmp_path):
    """Verify run_autonomous_cycle refuses malformed digests and fabricated zero_dig bindings."""
    db_path = str(tmp_path / "sclass_guard.sqlite")
    client = SClassClient.connect(db_path)
    workspace = "default"

    intent = "Implement a Cache with eviction operations"
    submit_signed_test_intent(client, intent, workspace)

    zero_dig = sem.Digest("sha256:" + "0" * 64)
    valid_sb = sem.StateBinding(
        "ws", "rev1", "wg1", "pol1", "snap1",
        sem.Digest("sha256:" + "1" * 64),
        sem.Digest("sha256:" + "2" * 64),
        "b1", 1, "ep1",
        sem.Digest("sha256:" + "3" * 64),
    )
    fabricated_sb = sem.StateBinding(
        "ws", "rev1", "wg1", "pol1", "snap1",
        zero_dig, zero_dig, "b1", 1, "ep1", zero_dig,
    )

    seq_before = client.store.head(workspace).sequence
    state_before = client.get_state(workspace)

    # Case 1: Malformed / non-digest string
    with pytest.raises(PermissionError) as exc_info:
        client.run_autonomous_cycle(
            workspace, str(tmp_path),
            boundary=TestOnlyUnsandboxedBoundary(tmp_path),
            state_binding=valid_sb,
            request_content_digest="not-a-digest",
            context_digest="not-a-digest",
        )
    assert isinstance(exc_info.value, StateBindingRefusalError)
    assert exc_info.value.reason_code == "MISSING_AUTHENTIC_STATE_BINDING"
    assert "request_content_digest" in exc_info.value.missing_items
    assert "context_digest" in exc_info.value.missing_items
    assert client.store.head(workspace).sequence == seq_before
    assert client.get_state(workspace).leases == state_before.leases

    # Case 2: Fabricated zero_dig in digests
    with pytest.raises(PermissionError) as exc_info:
        client.run_autonomous_cycle(
            workspace, str(tmp_path),
            boundary=TestOnlyUnsandboxedBoundary(tmp_path),
            state_binding=valid_sb,
            request_content_digest=zero_dig,
            context_digest=zero_dig,
        )
    assert isinstance(exc_info.value, StateBindingRefusalError)
    assert "request_content_digest" in exc_info.value.missing_items
    assert "context_digest" in exc_info.value.missing_items
    assert client.store.head(workspace).sequence == seq_before
    assert client.get_state(workspace).leases == state_before.leases

    # Case 3: Fabricated StateBinding containing zero_dig
    with pytest.raises(PermissionError) as exc_info:
        client.run_autonomous_cycle(
            workspace, str(tmp_path),
            boundary=TestOnlyUnsandboxedBoundary(tmp_path),
            state_binding=fabricated_sb,
            request_content_digest=sem.Digest("sha256:" + "a" * 64),
            context_digest=sem.Digest("sha256:" + "b" * 64),
        )
    assert isinstance(exc_info.value, StateBindingRefusalError)
    assert "state_binding" in exc_info.value.missing_items
    assert client.store.head(workspace).sequence == seq_before
    assert client.get_state(workspace).leases == state_before.leases

    client.close()

