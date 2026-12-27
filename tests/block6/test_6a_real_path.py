"""PR 6a-7 closure test: public API only real-path activate -> snapshot -> authorize -> provenance -> replay."""
from __future__ import annotations

import pathlib

import sclass_semantics_v6_0_1 as S
from sclass.guidance.provenance import resolve_state_binding_provenance
from sclass.lifecycle.collectors.digests import scan_emitted_digests
from sclass.lifecycle.collectors.authorization import submit_authorization
from tests.block6.test_6a_authorization import _build_dec, _setup_auth_env


def test_6a_real_path_activate_snapshot_authorize_replay_equal(tmp_path: pathlib.Path) -> None:
    ring, store, cp, ws, bundle, pol, snap = _setup_auth_env(tmp_path)
    try:
        dec = _build_dec(ring, store, ws, nid="n-1", did="dec-6a-real")
        res = submit_authorization(cp, ws, command_id="c-auth-6a", actor_id="human-1", sign_command=bundle.sign_command, decision=dec)  # type: ignore[arg-type]
        assert res.disposition.value == "APPLIED"

        st_live = store._load_canonical_state(ws)
        prov = resolve_state_binding_provenance(st_live, execution_generation=1, governing_budget_lineage_id="lineage-1")
        assert prov.status == "SOURCED"
        assert prov.reason_code == "OK"
        assert prov.binding is not None
        assert prov.binding.target_snapshot_digest == S.target_snapshot_digest(snap)
        assert scan_emitted_digests({
            "target_snapshot_digest": str(prov.binding.target_snapshot_digest),
            "causal_frontier_digest": str(prov.binding.causal_frontier_digest),
            "event_head_hash": str(prov.binding.event_head_hash),
        }) == []

        # Replay from genesis equals live state digest
        st_replay = store.replay(ws)
        assert S.engineering_state_digest(st_replay) == S.engineering_state_digest(st_live)
    finally:
        store.close()
