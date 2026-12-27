"""PR 6a-1 tests: AuthorityBundle & public-API POLICY_ACTIVATED wiring."""
from __future__ import annotations

import pathlib
from dataclasses import replace

import pytest

import sclass_runtime_v6_0_1 as R
import sclass_semantics_v6_0_1 as S
from sclass.lifecycle.authority import (
    AuthorityBundle,
    MissingAuthority,
    activate_policy,
    make_policy_approval,
    record_approval,
    validate_authority_bundle,
)
from tests.e2e import helpers as H
from tests.helpers.block6_authority import make_ephemeral_keyring


def _setup_cp(tmp_path: pathlib.Path, extra_ids: tuple[str, ...] = ()):
    ring = make_ephemeral_keyring(extra_ids=extra_ids)
    store = R.TestSQLiteEventStore(str(tmp_path / "sclass.sqlite"))
    cp = R.SClassControlPlane(store)
    ring.register_on(cp)
    pol = H.make_minimal_policy("policy-1", "pol-1")
    return ring, store, cp, pol


def test_activate_policy_positive_replay_equal(tmp_path: pathlib.Path) -> None:
    ring, store, cp, pol = _setup_cp(tmp_path)
    try:
        bundle = ring.make_bundle()
        res = activate_policy(cp, "ws-1", bundle, pol, command_id="c-pol-1")
        assert res.disposition is R.RuntimeDisposition.APPLIED
        st_live = store._load_canonical_state("ws-1")
        st_rep = store.replay("ws-1")
        assert S.engineering_state_digest(st_live) == S.engineering_state_digest(st_rep)
        assert st_live.policy_version == "pol-1"
        assert "verifier-1" in st_live.reducer_facts.get("verifier_profiles", R.FrozenMap.from_items())
        assert "human-1" in st_live.reducer_facts.get("principal_directory", R.FrozenMap.from_items())
        assert "human-1" in st_live.reducer_facts.get("principal_authority_ids", R.FrozenMap.from_items())
    finally:
        store.close()


def test_activate_policy_missing_fields_raise(tmp_path: pathlib.Path) -> None:
    _, store, cp, pol = _setup_cp(tmp_path)
    try:
        with pytest.raises(MissingAuthority):
            validate_authority_bundle("not-a-bundle")
        empty = AuthorityBundle()
        with pytest.raises(MissingAuthority):
            activate_policy(cp, "ws-1", empty, pol, command_id="c-empty")
    finally:
        store.close()


def test_activate_policy_unsigned_and_empty_key_rejected(tmp_path: pathlib.Path) -> None:
    ring, store, cp, pol = _setup_cp(tmp_path)
    try:
        bundle = ring.make_bundle()
        no_sig = replace(bundle, sign_command=lambda _cmd: None)  # type: ignore[arg-type]
        with pytest.raises(MissingAuthority):
            activate_policy(cp, "ws-1", no_sig, pol, command_id="c-unsig")
        empty_key = replace(bundle, actor_id="   ")
        with pytest.raises(MissingAuthority):
            activate_policy(cp, "ws-1", empty_key, pol, command_id="c-empty-key")
        empty_sig = replace(bundle, sign_command=lambda _cmd: R.SignatureBlock("ed25519", "human-1", "root", "c1", b""))
        with pytest.raises(MissingAuthority):
            activate_policy(cp, "ws-1", empty_sig, pol, command_id="c-empty-sig")
    finally:
        store.close()


def test_activate_policy_wrong_signer_denied(tmp_path: pathlib.Path) -> None:
    ring, store, cp, pol = _setup_cp(tmp_path, extra_ids=("other-h",))
    try:
        bundle = replace(
            ring.make_bundle(),
            sign_command=lambda cmd: ring.sign_command_with(ring.extra_privs["other-h"], "other-h", cmd),
        )
        with pytest.raises(MissingAuthority, match="does not match actor_id"):
            activate_policy(cp, "ws-1", bundle, pol, command_id="c-wrong-sig")
        # Direct wrong-signer command with bad signature bytes is denied by cp.submit()
        bad_sig = replace(bundle, sign_command=lambda cmd: R.SignatureBlock("ed25519", "human-1", "root", "c1", b"x" * 64))
        res = activate_policy(cp, "ws-1", bad_sig, pol, command_id="c-bad-sig")
        assert res.disposition is R.RuntimeDisposition.DENIED
    finally:
        store.close()


def test_activate_policy_malformed_maps_and_unknown_principal(tmp_path: pathlib.Path) -> None:
    ring, store, cp, pol = _setup_cp(tmp_path)
    try:
        bundle = ring.make_bundle()
        for bad_bundle in (
            replace(bundle, principal_directory={"": "human"}),
            replace(bundle, principal_directory={"human-1": "  "}),
            replace(bundle, principal_authority_ids={123: "a"}),  # type: ignore[dict-item]
            replace(bundle, verifier_profiles={"v": "not-profile"}),  # type: ignore[dict-item]
            replace(bundle, pinned_keys=None),
            replace(bundle, now_ns=True),  # type: ignore[arg-type]
        ):
            with pytest.raises(MissingAuthority):
                validate_authority_bundle(bad_bundle)

        # Unknown principal rejected fail-closed by activate_policy
        unknown_bundle = replace(bundle, actor_id="unknown-human")
        with pytest.raises(MissingAuthority, match="not in principal_directory"):
            activate_policy(cp, "ws-1", unknown_bundle, pol, command_id="c-unk")
    finally:
        store.close()


def test_activate_policy_revoked_verifier_by_later_activation(tmp_path: pathlib.Path) -> None:
    ring, store, cp, pol = _setup_cp(tmp_path)
    try:
        b1 = ring.make_bundle()
        assert activate_policy(cp, "ws-1", b1, pol, command_id="c-pol-1").disposition is R.RuntimeDisposition.APPLIED
        pol2 = replace(pol, policy_version="pol-2")
        b2 = replace(b1, verifier_profiles={})
        assert activate_policy(cp, "ws-1", b2, pol2, command_id="c-pol-2", approval_id="app-pol-2").disposition is R.RuntimeDisposition.APPLIED
        st = store._load_canonical_state("ws-1")
        assert "verifier-1" not in st.reducer_facts.get("verifier_profiles", R.FrozenMap.from_items())
    finally:
        store.close()


def test_activate_policy_alias_double_count_counts_as_one_approver(tmp_path: pathlib.Path) -> None:
    ring, store, cp, pol = _setup_cp(tmp_path, extra_ids=("alice", "alice-alias"))
    try:
        bundle = ring.make_bundle(
            principal_directory={"human-1": "human", "alice": "human", "alice-alias": "human"},
            principal_authority_ids={"human-1": "auth-root", "alice": "same-auth", "alice-alias": "same-auth"},
        )
        assert activate_policy(cp, "ws-1", bundle, pol, command_id="c-pol-alias").disposition is R.RuntimeDisposition.APPLIED
        st = store._load_canonical_state("ws-1")
        pol_dig = S.digest("sclass/policy/v1", pol)
        t0 = R.UtcInstant(ring.now_ns - 1_000_000_000)
        t1 = R.UtcInstant(ring.now_ns + 60_000_000_000)

        def _rec(aid: str, pid: str, priv):
            u = S.ApprovalRecord(
                aid, S.ApprovalKind.DUAL_AUTHORIZATION, pid, "human", "ws-1",
                pol_dig, pol.policy_version, pol_dig, t0, t1,
                R.SignatureBlock("ed25519", pid, "root", "c1", b""),
            )
            sig = ring.sign_approval_with(priv, pid, u)
            return replace(u, signature=sig)

        r1 = _rec("ap-1", "alice", ring.extra_privs["alice"])
        r2 = _rec("ap-2", "alice-alias", ring.extra_privs["alice-alias"])
        aset = S.ApprovalSet("set-1", S.ApprovalKind.DUAL_AUTHORIZATION, "ws-1", pol_dig, pol.policy_version, pol_dig, 2, (r1, r2), "requester")
        pdir = st.reducer_facts.get("principal_directory")
        paids = st.reducer_facts.get("principal_authority_ids")
        res_as = S.validate_approval_set(aset, frozenset({"ap-1", "ap-2"}), R.UtcInstant(ring.now_ns), pdir, 2, principal_authority_ids=paids)
        assert res_as is not S.ApprovalSetResult.VALID
    finally:
        store.close()


def test_activate_policy_stale_head_rejected(tmp_path: pathlib.Path) -> None:
    ring, store, cp, pol = _setup_cp(tmp_path)
    try:
        bundle = ring.make_bundle()
        assert activate_policy(cp, "ws-1", bundle, pol, command_id="c-pol-1").disposition is R.RuntimeDisposition.APPLIED
        genesis_head = S.genesis_engineering_state("ws-1").event_head_hash
        pol2 = replace(pol, policy_version="pol-2")
        res = activate_policy(cp, "ws-1", bundle, pol2, command_id="c-pol-stale", approval_id="app-pol-2", expected_head=genesis_head)
        assert res.disposition is R.RuntimeDisposition.STALE_HEAD
    finally:
        store.close()


def test_record_approval_public_path(tmp_path: pathlib.Path) -> None:
    ring, store, cp, pol = _setup_cp(tmp_path)
    try:
        bundle = ring.make_bundle()
        rec = make_policy_approval(bundle, approval_id="app-x", workspace_id="ws-1", policy=pol)
        sv = S.SignatureVerificationRecord(
            rec.approval_id,
            S.approval_signed_payload_digest(rec),
            S.signature_block_digest(rec.signature),
            "human-1",
            S.SignatureVerificationResult.VALID,
            R.UtcInstant(ring.now_ns),
        )
        res = record_approval(
            cp, "ws-1", command_id="c-app-1", actor_id="human-1",
            sign_command=bundle.sign_command,  # type: ignore[arg-type]
            approval_record=rec,
            signature_verification=sv,
        )
        assert res.disposition is R.RuntimeDisposition.APPLIED
    finally:
        store.close()
