"""Proof & regression suite for R1 frozen-semantics errata (E-SEM-2 & E-SM-1; TD-22 & TD-23)."""

from __future__ import annotations

import copy
import dataclasses
import pathlib
import sys
import time
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
for p in (str(REPO_ROOT / "10-CONFORMANCE"), str(REPO_ROOT / "20-RUNTIME")):
    if p not in sys.path:
        sys.path.insert(0, p)

import sclass_semantics_v6_0_1 as S
from sclass_runtime_v6_0_1 import SClassControlPlane, SQLiteEventStore, command_signature_message


ALLOWED_WAIVER_SOURCES = (
    S.ObligationStatus.PENDING,
    S.ObligationStatus.READY,
    S.ObligationStatus.BLOCKED,
    S.ObligationStatus.FAILED,
    S.ObligationStatus.REPAIR_REQUIRED,
    S.ObligationStatus.STALE,
)

EXCLUDED_WAIVER_SOURCES = (
    S.ObligationStatus.IN_PROGRESS,
    S.ObligationStatus.SATISFIED,
    S.ObligationStatus.CANCELLED,
    S.ObligationStatus.SUPERSEDED,
    S.ObligationStatus.WAIVED,
    S.ObligationStatus.INVALIDATED,
)


def _sign_artifact(obj, domain: str, priv: Ed25519PrivateKey, *, key_id: str, trust_root: str) -> S.SignatureBlock:
    fields_without_sig = tuple(getattr(obj, f.name) for f in dataclasses.fields(type(obj)) if f.name != "signature")
    sig_raw = priv.sign(S.signature_preimage(domain, fields_without_sig))
    return S.SignatureBlock("ed25519", key_id, trust_root, "c1", sig_raw)


def _sign_cmd(cmd: S.Command, priv: Ed25519PrivateKey, *, key_id: str, trust_root: str) -> S.Command:
    msg = command_signature_message(cmd)
    return S.replace(cmd, actor_signature=S.SignatureBlock("ed25519", key_id, trust_root, "c1", priv.sign(msg)))


def _seed_workspace_with_obligation(
    status: S.ObligationStatus = S.ObligationStatus.READY,
    risk_tier: S.RiskTier = S.RiskTier.MODERATE,
    ws_id: str = "ws-r1",
):
    priv = Ed25519PrivateKey.generate()
    pub = priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    ts = S.UtcInstant(1_700_000_000_000_000_000)
    d1 = S.Digest("sha256:" + "1" * 64)
    tsnap = S.TargetSnapshot("snap-1", ws_id, d1, d1, None, None, d1, d1, d1, (), S.FrozenMap.from_items(), "6.0.1", ts)
    es = S.EngineeringSnapshot("es-1", 1, d1, S.GitCommitState("b", "t", d1), "wm", "6.0.1", "c", "6.0.1", "py", d1)
    si = S.StructuredIntent(1, "verify r1 errata", ("a.py",), (), ("a.py",), ("pass",))
    obj = S.CanonicalObjective("obj-1", ws_id, (S.ObjectiveRevision("rev-1", 1, si, (), (), (), es, None),))
    indep = S.IndependenceProfile(*(S.IndependenceLevel.NONE,) * 5)
    cp_prof = S.ControlProfile(S.AuthorizationMode.AUTO, S.IsolationLevel.PROCESS, (), indep, 3, True)
    wr = S.WaiverRules(("human-1",), 10**9, False)
    z = S.ResourceBudget(10, 1024, 1000, 60000, 100000, 64, 100, 1000, 10, 1000, 10)
    pol = S.Policy(
        "pol-1",
        "6.0.1",
        S.RiskMapping("rm", (), S.FrozenMap.from_items(((t, cp_prof) for t in S.RiskTier))),
        S.AuthorizationRules(60000, 60000, ("w",), False, ()),
        S.EvidenceRules((), False, 1024),
        S.RetryRules(3, 1),
        S.BudgetRules(z, 5000),
        S.ProviderEgressPolicy((), S.DataClassification.SECRET, (), False, True),
        S.ReleaseRules(("test",), (), True, 1000),
        wr,
        S.DependencyRules(False, True),
        S.DataClassificationPolicy(S.DataClassification.PUBLIC, ()),
        S.RedactionPolicy((), "[R]", False),
        S.RetentionPolicy(1, 1, 1),
        S.TelemetryPrivacyPolicy((), True, True),
        1,
        "f1",
        S.Digest("sha256:" + "f" * 64),
    )
    ctr = S.AcceptanceContract(
        "ctr-1",
        "obl-1",
        1,
        (S.RequiredEvidence("e1", S.EvidenceKind.PERFORMANCE, "b", indep, (), True, 1),),
        S.EvidenceComposition(S.CompositionMode.ALL_OF, 0),
        wr,
        S.Authority.USER,
    )
    obl = S.Obligation("obl-1", "obj-1", 1, "check", S.ObligationKind.PERFORMANCE, risk_tier, S.ObligationStatus.PENDING, frozenset(), "ctr-1", None)
    sys_actor = S.ActorIdentity("system", S.ActorKind.SYSTEM, None)
    seeds = [
        (S.EventType.OBJECTIVE_CREATED, "obj-1", S.FrozenMap.from_items((("objective", obj),))),
        (S.EventType.POLICY_ACTIVATED, "pol-1", S.FrozenMap.from_items((("policy", pol), ("policy_digest", S.digest("sclass/policy/v1", pol))))),
        (S.EventType.WORKSPACE_ROLLED_BACK, "snap-1", S.FrozenMap.from_items((("target_snapshot", tsnap),))),
        (S.EventType.ACCEPTANCE_CONTRACT_REVISED, "ctr-1", S.FrozenMap.from_items((("acceptance_contract", ctr), ("contract_id", "ctr-1")))),
        (S.EventType.OBLIGATION_CREATED, "obl-1", S.FrozenMap.from_items((("obligation", obl), ("obligation_id", "obl-1")))),
    ]
    st = S.genesis_engineering_state(ws_id)
    for idx, (et, aid, pay) in enumerate(seeds, 1):
        ev = S.CanonicalEvent.create(f"e-{idx}", f"c-{idx}", ws_id, idx, et, 1, aid, sys_actor, f"ca-{idx}", f"co-{idx}", pay, st.event_head_hash, "6.0.1", "6.0.1", ts)
        st = S.REFERENCE_REDUCER.reduce(st, ev)
    if status is not S.ObligationStatus.PENDING:
        obl_cur = S.replace(st.obligations._obligations["obl-1"], status=status)
        st = S.replace(
            st,
            obligations=S.replace(st.obligations, _obligations=S.FrozenMap.from_items((("obl-1", obl_cur),))),
            reducer_facts=S.FrozenMap.from_items(
                (k, S.FrozenMap.from_items((("obl-1", status.value),)) if k == "ObligationStatus" else v)
                for k, v in st.reducer_facts.items()
            ),
        )
    return st, priv, pub, ts


def _make_waiver_event(st: S.EngineeringState, priv: Ed25519PrivateKey, ts: S.UtcInstant, *, rationale: str = "valid rationale"):
    ws_id = st.workspace_id
    base_sig = S.SignatureBlock("ed25519", "key-1", "root-1", "c1", b"\x00" * 64)
    w_u = S.AcceptedRiskWaiver(
        "w-1",
        "obl-1",
        (S.EvidenceKind.PERFORMANCE,),
        S.RequestedEffect((), (), (), S.FrozenMap.from_items(), (), (), S.ResourceBudget(0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0), None),
        "6.0.1",
        "rev-1",
        ws_id,
        "human-1",
        "aset-1",
        rationale,
        ts,
        S.UtcInstant(ts.epoch_ns + 10**11),
        base_sig,
    )
    sig = _sign_artifact(w_u, "sclass/waiver-signed-payload/v1", priv, key_id="key-1", trust_root="root-1")
    waiver = S.replace(w_u, signature=sig)
    actor = S.ActorIdentity("system", S.ActorKind.SYSTEM, None)
    return waiver, S.CanonicalEvent.create(
        "ew",
        "cw",
        ws_id,
        st.event_sequence + 1,
        S.EventType.WAIVER_GRANTED,
        1,
        "obl-1",
        actor,
        "cw",
        "cw",
        S.FrozenMap.from_items((("waiver", waiver), ("waiver_id", "w-1"))),
        st.event_head_hash,
        "6.0.1",
        "6.0.1",
        ts,
    )


def test_r1_decision_events_materialize_and_replay_digest_deterministic(tmp_path: pathlib.Path) -> None:
    ws_id = "ws-r1-dec"
    store = SQLiteEventStore(str(tmp_path / "r1_dec.sqlite"))
    cp = SClassControlPlane(store)
    try:
        priv = Ed25519PrivateKey.generate()
        pub = priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        cp.keys.add_root("root-d")
        cp.keys.register("key-d", "root-d", pub, 0, 2**63 - 1)
        actor = S.ActorIdentity("human-d", S.ActorKind.HUMAN, None)
        ts = S.UtcInstant(1_700_000_000_000_000_000)
        dec = S.Decision(
            "dec-r1-1",
            "Materialize decisions cleanly?",
            (S.DecisionOption("opt-a", "Yes", 1, 9000),),
            "opt-a",
            "R1 audit verification",
            (),
            (),
            "6.0.1",
            "scope",
            (),
            None,
            "human-d",
        )
        c1 = _sign_cmd(
            S.Command("cmd-d1", ws_id, actor, S.EventType.DECISION_CREATED, S.FrozenMap.from_items((("decision", dec),)), S.GENESIS_EVENT_HASH, None, "dec-r1-1"),
            priv,
            key_id="key-d",
            trust_root="root-d",
        )
        assert cp.submit(c1).disposition.name == "APPLIED"
        out = S.DecisionOutcome("dec-r1-1", "APPROVED", 1, 9000, ts)
        c2 = _sign_cmd(
            S.Command(
                "cmd-d2",
                ws_id,
                actor,
                S.EventType.DECISION_OUTCOME_RECORDED,
                S.FrozenMap.from_items((("outcome", out),)),
                store._load_canonical_state(ws_id).event_head_hash,
                None,
                "dec-r1-1",
            ),
            priv,
            key_id="key-d",
            trust_root="root-d",
        )
        assert cp.submit(c2).disposition.name == "APPLIED"
        r1 = store.replay(ws_id)
        r2 = store.replay(ws_id)
        assert r1.decisions["dec-r1-1"] == dec
        assert r1.decision_outcomes["dec-r1-1"] == out
        assert S.engineering_state_digest(r1) == S.engineering_state_digest(r2)
    finally:
        store.close()


@pytest.mark.parametrize("src_status", ALLOWED_WAIVER_SOURCES, ids=lambda s: s.value)
def test_r1_waiver_granted_commits_from_all_6_allowed_sources(src_status: S.ObligationStatus) -> None:
    st, priv, _, ts = _seed_workspace_with_obligation(status=src_status)
    waiver, ev_w = _make_waiver_event(st, priv, ts)
    nxt = S.REFERENCE_REDUCER.reduce(st, ev_w)
    assert nxt.obligations._obligations["obl-1"].status is S.ObligationStatus.WAIVED
    assert nxt.reducer_facts["ObligationStatus"]["obl-1"] == "WAIVED"
    assert nxt.waivers["w-1"] == waiver


@pytest.mark.parametrize("src_status", EXCLUDED_WAIVER_SOURCES, ids=lambda s: s.value)
def test_r1_waiver_granted_rejected_from_all_excluded_sources(src_status: S.ObligationStatus) -> None:
    st, priv, _, ts = _seed_workspace_with_obligation(status=src_status)
    _waiver, ev_w = _make_waiver_event(st, priv, ts)
    with pytest.raises(ValueError):
        S.REFERENCE_REDUCER.reduce(st, ev_w)


@pytest.mark.parametrize("bad_rationale", ("", "   ", "\n\t "))
def test_r1_waiver_rejects_empty_or_whitespace_rationale(bad_rationale: str) -> None:
    st, priv, _, ts = _seed_workspace_with_obligation(status=S.ObligationStatus.READY)
    _waiver, ev_w = _make_waiver_event(st, priv, ts, rationale=bad_rationale)
    with pytest.raises(ValueError, match="waiver failed canonical validation"):
        S.REFERENCE_REDUCER.reduce(st, ev_w)


def test_r1_waiver_rejects_critical_risk_obligation() -> None:
    st, priv, _, ts = _seed_workspace_with_obligation(status=S.ObligationStatus.READY, risk_tier=S.RiskTier.CRITICAL)
    _waiver, ev_w = _make_waiver_event(st, priv, ts)
    with pytest.raises(ValueError, match="waiver failed canonical validation"):
        S.REFERENCE_REDUCER.reduce(st, ev_w)


def test_r1_waived_obligation_can_reach_spec_reopen_targets() -> None:
    st, priv, _, ts = _seed_workspace_with_obligation(status=S.ObligationStatus.READY)
    _waiver, ev_w = _make_waiver_event(st, priv, ts)
    waived_state = S.REFERENCE_REDUCER.reduce(st, ev_w)
    assert waived_state.obligations._obligations["obl-1"].status is S.ObligationStatus.WAIVED

    obl_sm = S.STATE_MACHINE_SOURCE["machines"]["ObligationStatus"]
    assert obl_sm["WAIVED"] == ["READY", "STALE", "SUPERSEDED"]

    # EVIDENCE_INVALIDATED moves WAIVED -> STALE via _mark_invalidation -> _machine_transition("ObligationStatus", "WAIVED", "STALE")
    actor = S.ActorIdentity("system", S.ActorKind.SYSTEM, None)
    inv_ev = S.CanonicalEvent.create(
        "ev-inv",
        "c-inv",
        waived_state.workspace_id,
        waived_state.event_sequence + 1,
        S.EventType.EVIDENCE_INVALIDATED,
        1,
        "obl-1",
        actor,
        "c-inv",
        "c-inv",
        S.FrozenMap.from_items((("invalidation_set", S.InvalidationSet(frozenset(), frozenset({"obl-1"}), frozenset())),)),
        waived_state.event_head_hash,
        "6.0.1",
        "6.0.1",
        ts,
    )
    stale_state = S.REFERENCE_REDUCER.reduce(waived_state, inv_ev)
    assert stale_state.obligations._obligations["obl-1"].status is S.ObligationStatus.STALE


@pytest.mark.parametrize("src_status", ALLOWED_WAIVER_SOURCES, ids=lambda s: f"drop_{s.value}_to_WAIVED")
def test_r1_mutation_dropping_any_new_waived_edge_kills(monkeypatch: pytest.MonkeyPatch, src_status: S.ObligationStatus) -> None:
    mutated = copy.deepcopy(S.STATE_MACHINE_SOURCE)
    mutated["machines"]["ObligationStatus"][src_status.value] = [
        t for t in mutated["machines"]["ObligationStatus"][src_status.value] if t != "WAIVED"
    ]
    monkeypatch.setattr(S, "STATE_MACHINE_SOURCE", mutated)
    st, priv, _, ts = _seed_workspace_with_obligation(status=src_status)
    _waiver, ev_w = _make_waiver_event(st, priv, ts)
    with pytest.raises(ValueError, match=f"illegal ObligationStatus transition {src_status.value}->WAIVED"):
        S.REFERENCE_REDUCER.reduce(st, ev_w)


def test_r1_golden_genesis_replay_digest_unchanged() -> None:
    from tools.replay_genesis_digest import run_dual_replay

    res = run_dual_replay()
    assert res["status"] == "PASS"
    assert res["dual_replay_digest_match"] is True
    assert res["expected_golden_digest_match"] is True
    assert res["sqlite_store_replay_digest_match"] is True


def test_r1_mutation_guards_fail_on_tampered_errata_and_weakened_waiver_check(tmp_path: pathlib.Path) -> None:
    import json
    import shutil
    from tools.gates.gate_frozen_diff import evaluate_frozen_diffs
    from tools.gates.gate_kernel_bytes import PACKAGE_STATE_MACHINES_SHA256, strip_e_sm_1_erratum
    import hashlib

    for d in ("00-SPEC", "10-CONFORMANCE", "20-RUNTIME", "governance", "docs"):
        if (REPO_ROOT / d).exists():
            shutil.copytree(REPO_ROOT / d, tmp_path / d)
    reloc_src = REPO_ROOT / "tests" / "conformance_ext" / "test_sclass_v6_0_1_property.py"
    reloc_dst = tmp_path / "tests" / "conformance_ext"
    reloc_dst.mkdir(parents=True, exist_ok=True)
    shutil.copy(reloc_src, reloc_dst / reloc_src.name)

    # Mutate state-machines.v6.0.1.json with an unauthorized extra edge IN_PROGRESS->WAIVED
    sm_path = tmp_path / "10-CONFORMANCE" / "state-machines.v6.0.1.json"
    sm_data = json.loads(sm_path.read_text(encoding="utf-8"))
    sm_data["machines"]["ObligationStatus"]["IN_PROGRESS"].append("WAIVED")
    sm_path.write_text(json.dumps(sm_data, indent=2) + "\n", encoding="utf-8")

    ok, _ = evaluate_frozen_diffs(tmp_path)
    assert ok is False
    stripped = strip_e_sm_1_erratum(sm_path.read_bytes())
    assert hashlib.sha256(stripped).hexdigest() != PACKAGE_STATE_MACHINES_SHA256

    # Mutate validate_waiver rationale & source state guards by verifying unmutated semantics catches both
    st_ready, priv, _, ts = _seed_workspace_with_obligation(status=S.ObligationStatus.READY)
    w_empty, _ = _make_waiver_event(st_ready, priv, ts, rationale="   ")
    assert S.validate_waiver(w_empty, st_ready, st_ready.active_policy, ts) is False
    st_waived, priv2, _, ts2 = _seed_workspace_with_obligation(status=S.ObligationStatus.WAIVED)
    w_reopen, _ = _make_waiver_event(st_waived, priv2, ts2, rationale="re-waive attempt")
    assert S.validate_waiver(w_reopen, st_waived, st_waived.active_policy, ts2) is False

