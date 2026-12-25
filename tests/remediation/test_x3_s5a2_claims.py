"""X3 Session S5a-2 behavioral kill tests for claim_ledger, performance_claims, isolation_claims."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
import hashlib
import pytest

from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY
from sclass.product.artifacts import c1_canonical_encode
from sclass.product.claim_ledger import (
    ClaimRecord,
    ClaimType,
    EvaluatorResolution,
    InMemoryCanonicalDependencyResolver,
    InMemoryKernelEvidenceResolver,
    InMemoryObligationClosureResolver,
    InMemoryRepositoryIntelligenceIndex,
    ReferenceKind,
    VALID_CLAIM_TYPES,
    VALID_REFERENCE_KINDS,
    evaluate_f7_claim,
    evaluate_f7_claim_ledger,
    evaluate_f7_claims,
)
from sclass.product.gate import GateState
from sclass.product.isolation_claims import (
    evaluate_b4_e_gate,
    evaluate_pd_ch4_002_execution_claim_receipt,
    evaluate_pd_ch4_005_evidence_freshness_identity,
    evaluate_pd_ch4_006_canonical_closure_vs_prose,
    evaluate_pd_ch4_010_test_input_write_isolation,
    evaluate_pd_ch4_014_authorized_delta_scope,
    evaluate_pd_ch4_016_independent_evidence_producers,
)
from sclass.product.performance_claims import (
    PerformanceClaim,
    PerformancePolicy,
    evaluate_pd_ch5_011_performance_measurement,
    evaluate_performance_claim,
    evaluate_performance_gate,
)
from sclass.product.trust_model import GateState as TrustGateState

AUTH = QUALIFIED_EVALUATOR_BOUNDARY
NON_INTERNED_AUTH = "".join(list(QUALIFIED_EVALUATOR_BOUNDARY))


def _assert_fail(res, must_id: str, detail: str, state=GateState.MISSING) -> None:
    assert res.state == state
    assert res.must_id == must_id
    assert res.detail == detail


def _assert_trust_fail(res, must_id: str, detail: str) -> None:
    assert res.state == TrustGateState.MISSING
    assert res.must_id == must_id
    assert res.detail == detail


# =============================================================================
# claim_ledger
# =============================================================================


def test_claim_record_model_validation_and_roundtrip() -> None:
    assert VALID_CLAIM_TYPES == frozenset({"reference", "behavioral", "completion"})
    assert VALID_REFERENCE_KINDS == frozenset({"symbol", "import", "package", "api"})
    assert EvaluatorResolution.RESOLVED.value == "RESOLVED"
    assert EvaluatorResolution.MISSING.value == "MISSING"

    # Default created_by_delta=False and frozen dataclass
    rec = ClaimRecord(claim_id="C1", type="reference", subject="pkg.fn", evidence_refs=["ev2", "ev1"])
    assert rec.created_by_delta is False
    assert rec.evidence_refs == ("ev2", "ev1")
    expected_payload = "C1|reference||pkg.fn|False|ev1,ev2"
    expected_digest = hashlib.sha256(c1_canonical_encode(expected_payload)).hexdigest()
    assert rec.content_digest == expected_digest
    with pytest.raises(FrozenInstanceError):
        rec.subject = "other"  # type: ignore[misc]

    # Pre-supplied content_digest is preserved
    custom = ClaimRecord(
        claim_id="C2",
        type="reference",
        subject="mod.sym",
        evidence_refs=("ev1",),
        reference_kind="symbol",
        created_by_delta=True,
        target_snapshot_ref="snap-1",
        dependency_digest="sha256:dep",
        expected_dependency_digest="sha256:exp",
        canonical_dependency_set_digest="sha256:set",
        content_digest="custom-digest",
    )
    assert custom.content_digest == "custom-digest"
    d = custom.to_dict()
    assert d == {
        "claim_id": "C2",
        "type": "reference",
        "subject": "mod.sym",
        "created_by_delta": True,
        "evidence_refs": ["ev1"],
        "content_digest": "custom-digest",
        "reference_kind": "symbol",
        "target_snapshot_ref": "snap-1",
        "dependency_digest": "sha256:dep",
        "expected_dependency_digest": "sha256:exp",
        "canonical_dependency_set_digest": "sha256:set",
    }
    assert ClaimRecord.from_dict(d) == custom

    # Minimal to_dict omits optional None fields
    d_min = rec.to_dict()
    assert "reference_kind" not in d_min
    assert "target_snapshot_ref" not in d_min
    assert "dependency_digest" not in d_min
    assert "expected_dependency_digest" not in d_min
    assert "canonical_dependency_set_digest" not in d_min
    assert d_min["content_digest"] == expected_digest

    # Explicit empty content_digest on to_dict fallback covered via object.__setattr__
    empty_dig = ClaimRecord(claim_id="C3", type="behavioral", subject="s")
    object.__setattr__(empty_dig, "content_digest", None)
    assert empty_dig.to_dict()["content_digest"] == ""

    # from_dict fallback target_snapshot key and default created_by_delta=False
    from_snap = ClaimRecord.from_dict({
        "claim_id": "C4",
        "type": "reference",
        "subject": "s",
        "target_snapshot": "fallback-snap",
    })
    assert from_snap.target_snapshot_ref == "fallback-snap"
    assert from_snap.created_by_delta is False
    assert from_snap.reference_kind is None
    assert from_snap.evidence_refs == ()

    # reference_kind with reference_kind set in digest calculation
    with_kind = ClaimRecord(claim_id="C5", type="reference", subject="s", reference_kind="api")
    expected_wk = hashlib.sha256(c1_canonical_encode("C5|reference|api|s|False|")).hexdigest()
    assert with_kind.content_digest == expected_wk

    # Validation errors on __post_init__ (exact messages kill str_empty & from_dict fallback mutants)
    with pytest.raises(ValueError, match=r"^ClaimRecord requires a non-empty string 'claim_id'$"):
        ClaimRecord(claim_id="", type="reference", subject="s")
    with pytest.raises(ValueError, match=r"^ClaimRecord requires a non-empty string 'type'$"):
        ClaimRecord(claim_id="C1", type="", subject="s")
    with pytest.raises(ValueError, match=r"^ClaimRecord requires a non-empty string 'subject'$"):
        ClaimRecord(claim_id="C1", type="reference", subject="")
    with pytest.raises(ValueError, match=r"^ClaimRecord requires 'created_by_delta' to be a strict boolean \(True or False\), got int$"):
        ClaimRecord(claim_id="C1", type="reference", subject="s", created_by_delta=1)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match=r"^ClaimRecord requires 'reference_kind' to be one of \['api', 'import', 'package', 'symbol'\] or None, got 'bogus'$"):
        ClaimRecord(claim_id="C1", type="reference", subject="s", reference_kind="bogus")
    with pytest.raises(ValueError, match=r"^ClaimRecord requires 'reference_kind' to be one of \['api', 'import', 'package', 'symbol'\] or None, got '123'$"):
        ClaimRecord(claim_id="C1", type="reference", subject="s", reference_kind=123)  # type: ignore[arg-type]

    # Validation errors on from_dict (exact messages kill M0089/M0094/M0097/M0098/M0102/M0103)
    with pytest.raises(ValueError, match=r"^ClaimRecord\.from_dict requires a Mapping$"):
        ClaimRecord.from_dict(["not", "a", "mapping"])  # type: ignore[arg-type]
    with pytest.raises(ValueError, match=r"^ClaimRecord\.from_dict requires 'created_by_delta' to be a strict boolean \(True or False\), got str$"):
        ClaimRecord.from_dict({"claim_id": "C1", "type": "reference", "subject": "s", "created_by_delta": "yes"})
    with pytest.raises(ValueError, match=r"^ClaimRecord\.from_dict requires 'reference_kind' to be one of \['api', 'import', 'package', 'symbol'\] or None, got 'bad'$"):
        ClaimRecord.from_dict({"claim_id": "C1", "type": "reference", "subject": "s", "reference_kind": "bad"})
    with pytest.raises(ValueError, match=r"^ClaimRecord\.from_dict requires 'reference_kind' to be one of \['api', 'import', 'package', 'symbol'\] or None, got '42'$"):
        ClaimRecord.from_dict({"claim_id": "C1", "type": "reference", "subject": "s", "reference_kind": 42})


def test_claim_ledger_resolvers_and_evaluate_f7_claim() -> None:
    idx = InMemoryRepositoryIntelligenceIndex(pre_delta_symbols=["pre_sym"], post_delta_overlay=["post_sym"])
    assert idx.resolve_reference("symbol", "pre_sym") is True
    assert idx.resolve_reference("symbol", "post_sym") is False
    assert idx.resolve_reference("symbol", "post_sym", post_delta=True) is True
    assert idx.resolve_reference("symbol", "pre_sym", post_delta=True) is False
    assert idx.resolve_reference("invalid", "pre_sym") is False
    assert idx.resolve_reference(123, "pre_sym") is False  # type: ignore[arg-type]

    dep = InMemoryCanonicalDependencyResolver({"pkgA": "sha256:aaa"})
    assert dep.get_canonical_digest("pkgA") == "sha256:aaa"
    assert dep.get_canonical_digest("missing") is None

    ev = InMemoryKernelEvidenceResolver(["ev-1"])
    assert ev.resolve_evidence("ev-1") is True
    assert ev.resolve_evidence("ev-2") is False

    obl = InMemoryObligationClosureResolver(["OBL-1"])
    assert obl.is_obligation_closed("OBL-1") is True
    assert obl.is_obligation_closed("OBL-2") is False

    # PD-F7-001 errors (include empty-string checks to kill or->and M0166/M0173/M0180)
    _assert_trust_fail(evaluate_f7_claim("just prose"), "PD-F7-001", "Prose alone MUST NOT create a claim; structured record required")
    _assert_trust_fail(evaluate_f7_claim(12345), "PD-F7-001", "Claim must be a structured ClaimRecord or Mapping")  # type: ignore[arg-type]
    _assert_trust_fail(evaluate_f7_claim({"claim_id": "", "type": "reference", "subject": "s"}), "PD-F7-001", "Structured claim missing required non-empty 'claim_id'")
    _assert_trust_fail(evaluate_f7_claim({"claim_id": "C", "type": "", "subject": "s"}), "PD-F7-001", "Structured claim missing required non-empty 'type'")
    _assert_trust_fail(evaluate_f7_claim({"claim_id": "C", "type": "reference", "subject": ""}), "PD-F7-001", "Structured claim missing required non-empty 'subject'")
    _assert_trust_fail(evaluate_f7_claim({"type": "reference", "subject": "s"}), "PD-F7-001", "Structured claim missing required non-empty 'claim_id'")
    _assert_trust_fail(evaluate_f7_claim({"claim_id": "C", "subject": "s"}), "PD-F7-001", "Structured claim missing required non-empty 'type'")
    _assert_trust_fail(evaluate_f7_claim({"claim_id": "C", "type": "reference"}), "PD-F7-001", "Structured claim missing required non-empty 'subject'")
    _assert_trust_fail(evaluate_f7_claim({"claim_id": "C", "type": "reference", "subject": "s", "created_by_delta": 0}), "PD-F7-001", "Structured claim field 'created_by_delta' must be a strict boolean (True or False), got int")

    # PD-F7-005 & PD-F7-003 invalid registries
    _assert_trust_fail(evaluate_f7_claim({"claim_id": "C", "type": "bogus", "subject": "s"}), "PD-F7-005", "Invalid claim type 'bogus'; must be one of: ['behavioral', 'completion', 'reference']")
    _assert_trust_fail(evaluate_f7_claim({"claim_id": "C", "type": "reference", "subject": "s", "reference_kind": "bogus"}), "PD-F7-003", "Invalid reference_kind 'bogus'; must be one of: ['api', 'import', 'package', 'symbol']")
    _assert_trust_fail(evaluate_f7_claim({"claim_id": "C", "type": "reference", "subject": "s", "reference_kind": 99}), "PD-F7-003", "Invalid reference_kind '99'; must be one of: ['api', 'import', 'package', 'symbol']")

    # Non-list/tuple evidence_refs coerced to []
    _assert_trust_fail(
        evaluate_f7_claim({"claim_id": "C", "type": "behavioral", "subject": "s", "evidence_refs": "ev-1"}, evidence_resolver=ev),
        "PD-F7-002",
        "Behavioral claim lacks required evidence_refs",
    )

    # Behavioral claim
    beh = ClaimRecord(claim_id="CB", type=ClaimType.BEHAVIORAL.value, subject="s", evidence_refs=("ev-1",))
    _assert_trust_fail(evaluate_f7_claim(beh), "PD-F7-002", "Behavioral claim requires a caller-injected KernelEvidenceResolver; non-empty evidence_refs is not proof")
    _assert_trust_fail(evaluate_f7_claim({"claim_id": "CB", "type": "behavioral", "subject": "s"}, evidence_resolver=ev), "PD-F7-002", "Behavioral claim lacks required evidence_refs")
    _assert_trust_fail(evaluate_f7_claim({"claim_id": "CB", "type": "behavioral", "subject": "s", "evidence_refs": ["missing"]}, evidence_resolver=ev), "PD-F7-002", "Behavioral evidence_ref 'missing' not found in kernel evidence store")
    ok_beh = evaluate_f7_claim(beh, evidence_resolver=ev)
    assert ok_beh.state == TrustGateState.SATISFIED
    assert ok_beh.detail == "All claim ledger and reference verification rules satisfied"

    # Completion claim (uses obligation_ref or falls back to subject)
    _assert_trust_fail(evaluate_f7_claim({"claim_id": "CC", "type": "completion", "subject": "OBL-1", "evidence_refs": ["ev-1"]}), "PD-F7-005", "Completion claim requires a caller-injected ObligationClosureResolver; payload obligation_closed confers no authority")
    _assert_trust_fail(evaluate_f7_claim({"claim_id": "CC", "type": "completion", "subject": "OBL-X", "evidence_refs": ["ev-1"]}, obligation_resolver=obl), "PD-F7-005", "Governing obligation 'OBL-X' is not closed by admissible evidence")
    _assert_trust_fail(evaluate_f7_claim({"claim_id": "CC", "type": "completion", "subject": "s", "obligation_ref": "OBL-1", "evidence_refs": ["ev-1"]}, obligation_resolver=obl), "PD-F7-002", "Completion claim requires a caller-injected KernelEvidenceResolver")
    _assert_trust_fail(evaluate_f7_claim({"claim_id": "CC", "type": "completion", "subject": "OBL-1"}, obligation_resolver=obl, evidence_resolver=ev), "PD-F7-002", "Completion claim lacks required evidence_refs")
    _assert_trust_fail(evaluate_f7_claim({"claim_id": "CC", "type": "completion", "subject": "OBL-1", "evidence_refs": ["bad"]}, obligation_resolver=obl, evidence_resolver=ev), "PD-F7-002", "Completion evidence_ref 'bad' not found in kernel evidence store")
    assert evaluate_f7_claim({"claim_id": "CC", "type": "completion", "subject": "OBL-1", "evidence_refs": ["ev-1"]}, obligation_resolver=obl, evidence_resolver=ev).state == TrustGateState.SATISFIED

    # Package claim (expected_dependency_digest vs dependency_digest fallback)
    pkg_base = {"claim_id": "CP", "type": "reference", "reference_kind": ReferenceKind.PACKAGE.value, "subject": "pkgA"}
    _assert_trust_fail(evaluate_f7_claim(pkg_base), "PD-F7-003", "Package claim requires a caller-injected CanonicalDependencyResolver; candidate digests confer no authority")
    _assert_trust_fail(evaluate_f7_claim({**pkg_base, "subject": "nope"}, dependency_resolver=dep), "PD-F7-003", "Package 'nope' absent from CanonicalDependencySet")
    _assert_trust_fail(evaluate_f7_claim(pkg_base, dependency_resolver=dep), "PD-F7-003", "Package reference 'pkgA' cannot be resolved by name alone without digest verification")
    _assert_trust_fail(evaluate_f7_claim({**pkg_base, "dependency_digest": "sha256:wrong"}, dependency_resolver=dep), "PD-F7-003", "Package 'pkgA' dependency digest mismatch: expected 'sha256:wrong', resolved 'sha256:aaa'")
    assert evaluate_f7_claim({**pkg_base, "dependency_digest": "sha256:aaa"}, dependency_resolver=dep).state == TrustGateState.SATISFIED
    assert evaluate_f7_claim({**pkg_base, "expected_dependency_digest": "sha256:aaa"}, dependency_resolver=dep).state == TrustGateState.SATISFIED
    # ClaimRecord branch with dependency_digest fallback
    pkg_rec = ClaimRecord(claim_id="CP2", type="reference", reference_kind="package", subject="pkgA", dependency_digest="sha256:aaa")
    assert evaluate_f7_claim(pkg_rec, dependency_resolver=dep).state == TrustGateState.SATISFIED

    # Delta-created vs pre-existing reference claims (also None reference_kind -> "symbol")
    _assert_trust_fail(evaluate_f7_claim({"claim_id": "CD", "type": "reference", "subject": "post_sym", "created_by_delta": True}), "PD-F7-006", "Delta-created reference claim requires a caller-injected RepositoryIntelligenceIndex")
    _assert_trust_fail(evaluate_f7_claim({"claim_id": "CD", "type": "reference", "subject": "pre_sym", "created_by_delta": True}, repo_index=idx), "PD-F7-006", "Delta-created symbol 'pre_sym' absent from post-delta overlay in repository index")
    assert evaluate_f7_claim({"claim_id": "CD", "type": "reference", "subject": "post_sym", "created_by_delta": True}, repo_index=idx).state == TrustGateState.SATISFIED

    _assert_trust_fail(evaluate_f7_claim({"claim_id": "CE", "type": "reference", "subject": "pre_sym", "created_by_delta": False}), "PD-F7-004", "Pre-existing reference claim requires a caller-injected RepositoryIntelligenceIndex")
    _assert_trust_fail(evaluate_f7_claim({"claim_id": "CE", "type": "reference", "subject": "post_sym", "created_by_delta": False}, repo_index=idx), "PD-F7-004", "Pre-existing reference 'post_sym' absent from pre-delta view in repository index")
    assert evaluate_f7_claim({"claim_id": "CE", "type": "reference", "subject": "pre_sym", "created_by_delta": False}, repo_index=idx).state == TrustGateState.SATISFIED

    # Kind forwarding check
    seen_kinds = []

    class RecordingIndex:
        def resolve_reference(self, kind: str, subject: str, post_delta: bool = False) -> bool:
            seen_kinds.append((kind, subject, post_delta))
            return True

    evaluate_f7_claim({"claim_id": "K1", "type": "reference", "reference_kind": None, "subject": "a", "created_by_delta": True}, repo_index=RecordingIndex())
    evaluate_f7_claim({"claim_id": "K2", "type": "reference", "reference_kind": "api", "subject": "b", "created_by_delta": False}, repo_index=RecordingIndex())
    assert seen_kinds == [("symbol", "a", True), ("api", "b", False)]


def test_evaluate_f7_claim_ledger_and_sequence() -> None:
    idx = InMemoryRepositoryIntelligenceIndex(pre_delta_symbols=["pre_ok"], post_delta_overlay=["post_ok"])
    ev = InMemoryKernelEvidenceResolver(["ev-1"])
    obl = InMemoryObligationClosureResolver(["OBL-1"])

    _assert_trust_fail(evaluate_f7_claim_ledger({}), "PD-F7-001", "F7 claim ledger specification must be a non-empty mapping")
    _assert_trust_fail(evaluate_f7_claim_ledger("bad"), "PD-F7-001", "F7 claim ledger specification must be a non-empty mapping")  # type: ignore[arg-type]

    # Case A: composite — all 3 keys required to enter Case A
    comp = evaluate_f7_claim_ledger(
        {
            "reference_claim": {"claim_id": "R1", "type": "reference", "subject": "pre_ok"},
            "behavioral_claim": {"claim_id": "B1", "type": "behavioral", "subject": "x", "evidence_refs": ["ev-1"]},
            "completion_claim": {"claim_id": "C1", "type": "completion", "subject": "OBL-1", "evidence_refs": ["ev-1"]},
        },
        repo_index=idx,
        evidence_resolver=ev,
        obligation_resolver=obl,
    )
    assert isinstance(comp, dict)
    assert set(comp.keys()) == {"reference", "behavioral", "completion"}
    assert all(v.state == TrustGateState.SATISFIED for v in comp.values())

    # Only two of three keys falls through to Case C
    partial = evaluate_f7_claim_ledger(
        {
            "reference_claim": {"claim_id": "R1", "type": "reference", "subject": "pre_ok"},
            "behavioral_claim": {"claim_id": "B1", "type": "behavioral", "subject": "x"},
        }
    )
    _assert_trust_fail(partial, "PD-F7-001", "Structured claim missing required non-empty 'claim_id'")

    # Case B: all optional sub-cases present (verify kind/delta/evidence_refs forwarded!), and none present
    seen_calls = []

    class RecordingIdx:
        def resolve_reference(self, kind: str, subject: str, post_delta: bool = False) -> bool:
            seen_calls.append((kind, subject, post_delta))
            return subject == "post_ok"

    t6_all = evaluate_f7_claim_ledger(
        {
            "pre_delta_index": ["pre_ok"],
            "post_delta_overlay": ["post_ok"],
            "claim_subject": "post_ok",
            "absent_case_subject": "missing_post",
            "pre_existing_absent_subject": "missing_pre",
        },
        repo_index=RecordingIdx(),
    )
    assert isinstance(t6_all, dict)
    assert set(t6_all.keys()) == {"delta_created_present", "delta_created_absent", "pre_existing_absent"}
    assert t6_all["delta_created_present"].state == TrustGateState.SATISFIED
    assert t6_all["delta_created_absent"].must_id == "PD-F7-006"
    assert t6_all["pre_existing_absent"].must_id == "PD-F7-004"
    assert seen_calls == [
        ("symbol", "post_ok", True),
        ("symbol", "missing_post", True),
        ("symbol", "missing_pre", False),
    ]
    # Explicit overrides for reference_kind and created_by_delta flags in Case B
    seen_calls.clear()
    evaluate_f7_claim_ledger(
        {
            "pre_delta_index": [],
            "post_delta_overlay": [],
            "reference_kind": "api",
            "claim_subject": "s1",
            "created_by_delta": False,
            "absent_case_subject": "s2",
            "absent_case_created_by_delta": False,
            "pre_existing_absent_subject": "s3",
            "pre_existing_created_by_delta": True,
        },
        repo_index=RecordingIdx(),
    )
    assert seen_calls == [
        ("api", "s1", False),
        ("api", "s2", False),
        ("api", "s3", True),
    ]

    t6_empty = evaluate_f7_claim_ledger({"pre_delta_index": [], "post_delta_overlay": []}, repo_index=idx)
    assert t6_empty == {}

    # Case B with only pre_delta_index falls through to Case C
    t6_partial = evaluate_f7_claim_ledger({"pre_delta_index": []})
    _assert_trust_fail(t6_partial, "PD-F7-001", "Structured claim missing required non-empty 'claim_id'")

    # evaluate_f7_claims
    _assert_trust_fail(evaluate_f7_claims([]), "PD-F7-001", "No claims provided for evaluation")
    ok_seq = evaluate_f7_claims([{"claim_id": "R1", "type": "reference", "subject": "pre_ok"}], repo_index=idx)
    assert ok_seq.state == TrustGateState.SATISFIED
    assert ok_seq.detail == "All claims in ledger satisfied"
    bad_seq = evaluate_f7_claims(
        [
            {"claim_id": "R1", "type": "reference", "subject": "pre_ok"},
            {"claim_id": "R2", "type": "reference", "subject": "nope"},
        ],
        repo_index=idx,
    )
    assert bad_seq.must_id == "PD-F7-004"


# =============================================================================
# performance_claims
# =============================================================================


def test_performance_policy_and_claim_validation() -> None:
    # M0019 carry-forward: min_samples_p99=1 is valid (mutated < 2 raises!)
    default_pol = PerformancePolicy()
    assert default_pol.allowed_units == ("ms", "s", "seconds", "MB", "bytes", "files", "nodes", "edges", "%", "count")
    with pytest.raises(FrozenInstanceError):
        default_pol.min_samples_p99 = 5  # type: ignore[misc]
    p1 = PerformancePolicy(min_samples_p99=1, max_samples_cap=1)
    assert p1.min_samples_p99 == 1
    assert p1.max_samples_cap == 1
    with pytest.raises(ValueError, match="min_samples_p99 must be positive"):
        PerformancePolicy(min_samples_p99=0)
    with pytest.raises(ValueError, match="max_samples_cap must exceed min_samples_p99"):
        PerformancePolicy(min_samples_p99=10, max_samples_cap=9)

    pc_default = PerformanceClaim()
    assert pc_default.objective_status == "OPEN"
    with pytest.raises(FrozenInstanceError):
        pc_default.claim_id = "x"  # type: ignore[misc]

    pc = PerformanceClaim(claim_id="p1", sample_count=10, threshold=0)
    assert pc.sample_count == 10
    assert pc.threshold == 0
    with pytest.raises(TypeError, match="sample_count must be an integer"):
        PerformanceClaim(sample_count=True)  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="sample_count must be an integer"):
        PerformanceClaim(sample_count=10.5)  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="threshold must be numeric"):
        PerformanceClaim(threshold=False)  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="threshold must be numeric"):
        PerformanceClaim(threshold=float("nan"))
    with pytest.raises(TypeError, match="threshold must be numeric"):
        PerformanceClaim(threshold="10")  # type: ignore[arg-type]


def test_evaluate_performance_claim_all_branches() -> None:
    # Non-interned equal string accepted (kills L91 and->or) + custom policy overrides default
    assert evaluate_performance_claim({}, caller_authority=NON_INTERNED_AUTH).detail == "Unrecognized performance claim fixture"
    _assert_fail(evaluate_performance_claim({}, caller_authority="AGENT"), "PD-CH5-004", "Missing or unauthorized caller_authority; actual trust boundary is caller wiring")
    _assert_fail(evaluate_performance_claim("bad", caller_authority=AUTH), "PD-CH5-004", "Malformed performance claim: expected dict or PerformanceClaim, got str")
    assert evaluate_performance_claim(
        {"corpus_digest": "d", "unit": "ms", "percentile": 99, "sample_count": 1, "measured_result": 2},
        caller_authority=AUTH,
        policy=PerformancePolicy(min_samples_p99=1),
    ).state == GateState.SATISFIED
    # Single-key triggers for PD-CH5-011 branch (must_id, corpus_digest, percentile)
    _assert_fail(evaluate_performance_claim({"must_id": "PD-CH5-011"}, caller_authority=AUTH), "PD-CH5-011", "Performance claim omits measured corpus digest")
    _assert_fail(evaluate_performance_claim({"percentile": 99}, caller_authority=AUTH), "PD-CH5-011", "Performance claim omits measured corpus digest")
    _assert_fail(evaluate_performance_claim({"corpus_digest": "d"}, caller_authority=AUTH), "PD-CH5-011", "Performance claim omits measured unit")

    # PerformanceClaim instance input path
    pc = PerformanceClaim(
        claim_id="pc1",
        claim_text="latency under 50ms",
        corpus_digest="sha256:abc",
        sample_count=100,
        unit="ms",
        percentile="p99",
        threshold=50.0,
        measurement_window="2026-01",
        objective_status="OPEN",
    )
    _assert_fail(evaluate_performance_claim(pc, caller_authority=AUTH), "PD-CH5-011", "Performance claim omits or provides invalid measured result (must be positive number)")
    pc_empty = PerformanceClaim(claim_id="pc2")
    _assert_fail(evaluate_performance_claim(pc_empty, caller_authority=AUTH), "PD-CH5-004", "Claim text must be a non-empty string")

    # PD-CH5-004 claim checks
    _assert_fail(evaluate_performance_claim({"claim": "   "}, caller_authority=AUTH), "PD-CH5-004", "Claim text must be a non-empty string")
    _assert_fail(evaluate_performance_claim({"claim": 123}, caller_authority=AUTH), "PD-CH5-004", "Claim text must be a non-empty string")
    for bad_corpus, bad_win in [
        (None, "1h"),
        (123, "1h"),
        ("  ", "1h"),
        ("absent", "1h"),
        ("null", "1h"),
        ("c1", None),
        ("c1", 123),
        ("c1", "  "),
        ("c1", "absent"),
        ("c1", "null"),
    ]:
        _assert_fail(
            evaluate_performance_claim({"claim": "fast", "benchmark_corpus": bad_corpus, "measurement_window": bad_win}, caller_authority=AUTH),
            "PD-CH5-004",
            "Unsupported latency promise: benchmark corpus or measurement window absent or invalid type",
        )
    # Valid claim + corpus + window but no PD-CH5-011 fields -> unrecognized fixture
    _assert_fail(
        evaluate_performance_claim({"claim": "fast", "benchmark_corpus": "c1", "measurement_window": "1h"}, caller_authority=AUTH),
        "PD-CH5-004",
        "Unrecognized performance claim fixture",
    )

    base = {
        "corpus_digest": "sha256:corpus",
        "unit": "ms",
        "percentile": 99,
        "sample_count": 100,
        "measured_result": 12.5,
    }
    # corpus_digest errors
    for bad in [None, "", "  ", 42, "absent", "null"]:
        _assert_fail(evaluate_performance_claim({**base, "corpus_digest": bad}, caller_authority=AUTH), "PD-CH5-011", "Performance claim omits measured corpus digest")
    # unit errors
    for bad in [None, "", "  ", 42, "absent", "null"]:
        _assert_fail(evaluate_performance_claim({**base, "unit": bad}, caller_authority=AUTH), "PD-CH5-011", "Performance claim omits measured unit")
    # percentile errors
    for bad in [None, "absent", "null"]:
        _assert_fail(evaluate_performance_claim({**base, "percentile": bad}, caller_authority=AUTH), "PD-CH5-011", "Performance claim omits percentile declaration")
    _assert_fail(evaluate_performance_claim({**base, "percentile": "notnum"}, caller_authority=AUTH), "PD-CH5-011", "Invalid percentile format: notnum")
    _assert_fail(evaluate_performance_claim({**base, "percentile": True}, caller_authority=AUTH), "PD-CH5-011", "Percentile must be numeric or valid string format")
    _assert_fail(evaluate_performance_claim({**base, "percentile": []}, caller_authority=AUTH), "PD-CH5-011", "Percentile must be numeric or valid string format")
    for bad in [float("nan"), -0.1, 100.1]:
        _assert_fail(evaluate_performance_claim({**base, "percentile": bad}, caller_authority=AUTH), "PD-CH5-011", "Percentile value out of range (must be between 0 and 100)")

    # Percentile boundaries: 0.0, 94.9, 95.0, 98.9, 99.0, 100.0 + string parsing
    assert evaluate_performance_claim({**base, "percentile": 0.0, "sample_count": 10}, caller_authority=AUTH).explain["policy_min"] == 10
    assert evaluate_performance_claim({**base, "percentile": 100.0, "sample_count": 100}, caller_authority=AUTH).explain["policy_min"] == 100
    assert evaluate_performance_claim({**base, "percentile": "P95%", "sample_count": 20}, caller_authority=AUTH).explain["policy_min"] == 20
    _assert_fail(evaluate_performance_claim({**base, "percentile": 95.0, "sample_count": 19}, caller_authority=AUTH), "PD-CH5-011", "Sample count 19 below policy minimum of 20 for p95")
    assert evaluate_performance_claim({**base, "percentile": 94.9, "sample_count": 10}, caller_authority=AUTH).explain["policy_min"] == 10
    _assert_fail(evaluate_performance_claim({**base, "percentile": 99.0, "sample_count": 99}, caller_authority=AUTH), "PD-CH5-011", "Sample count 99 below policy minimum of 100 for p99")
    assert evaluate_performance_claim({**base, "percentile": 98.9, "sample_count": 20}, caller_authority=AUTH).explain["policy_min"] == 20
    assert evaluate_performance_claim({**base, "percentile": "p50", "sample_count": 10}, caller_authority=AUTH).explain["policy_min"] == 10

    # sample_count errors and max cap boundary
    for bad in [None, True, 10.0, "10"]:
        _assert_fail(evaluate_performance_claim({**base, "sample_count": bad}, caller_authority=AUTH), "PD-CH5-011", "Performance claim omits or provides non-integer sample count")
    assert evaluate_performance_claim({**base, "sample_count": 100_000}, caller_authority=AUTH).state == GateState.SATISFIED
    _assert_fail(evaluate_performance_claim({**base, "sample_count": 100_001}, caller_authority=AUTH), "PD-CH5-011", "Sample count 100001 exceeds policy maximum cap of 100000")

    # measured_result / measured_value fallback and errors (measured_result wins when both present)
    no_res = {k: v for k, v in base.items() if k != "measured_result"}
    assert evaluate_performance_claim({**no_res, "measured_value": 1}, caller_authority=AUTH).explain["measured_result"] == 1
    assert evaluate_performance_claim({**base, "measured_result": 7, "measured_value": 99}, caller_authority=AUTH).explain["measured_result"] == 7
    for bad in [None, True, "1", float("nan"), float("inf"), 0, -1]:
        _assert_fail(evaluate_performance_claim({**base, "measured_result": bad}, caller_authority=AUTH), "PD-CH5-011", "Performance claim omits or provides invalid measured result (must be positive number)")

    # OPEN objective requires non-empty string measured_evidence_ref
    for bad_ev in [None, "", "  ", 123]:
        _assert_fail(evaluate_performance_claim({**base, "objective_status": "OPEN", "measured_evidence_ref": bad_ev}, caller_authority=AUTH), "PD-CH5-011", "Unmeasured performance objective remains OPEN without bound evidence")
    ok_open = evaluate_performance_claim({**base, "objective_status": "OPEN", "measured_evidence_ref": "ev-1"}, caller_authority=AUTH)
    assert ok_open.state == GateState.SATISFIED
    assert ok_open.explain == {
        "corpus_digest": "sha256:corpus",
        "sample_count": 100,
        "unit": "ms",
        "percentile": 99,
        "measured_result": 12.5,
        "policy_min": 100,
    }

    # Dedicated entry points (empty payload with no corpus_digest/percentile kills M0233/M0234!)
    _assert_fail(evaluate_pd_ch5_011_performance_measurement("bad", caller_authority=AUTH), "PD-CH5-011", "Malformed payload: expected Mapping, got str")
    _assert_fail(evaluate_pd_ch5_011_performance_measurement({"unit": "ms"}, caller_authority=AUTH), "PD-CH5-011", "Performance claim omits measured corpus digest")
    assert evaluate_pd_ch5_011_performance_measurement(base, caller_authority=AUTH).state == GateState.SATISFIED
    assert evaluate_performance_gate(base, caller_authority=AUTH).state == GateState.SATISFIED


def test_performance_claim_dataclass_behavior_and_negative_twins() -> None:
    """Behavior + negative twins after mapping benchmark_corpus from PerformanceClaim.corpus_digest."""
    def _valid(**overrides):
        kw = dict(
            claim_id="pc-valid",
            claim_text="p99 latency under 50ms",
            corpus_digest="sha256:corpus-1",
            sample_count=100,
            unit="ms",
            percentile="p99",
            threshold=50.0,
            measurement_window="2026-12-01/2026-12-07",
            objective_status="CLOSED",
        )
        kw.update(overrides)
        return PerformanceClaim(**kw)

    # Fully valid PerformanceClaim passes PD-CH5-004 (claim + benchmark_corpus + window)
    # and all PD-CH5-011 fields present on the dataclass, stopping only at missing measured_result
    # (PerformanceClaim has no measured_result field, so it remains fail-closed MISSING[PD-CH5-011]).
    valid_res = evaluate_performance_claim(_valid(), caller_authority=AUTH)
    assert valid_res.state == GateState.MISSING
    assert valid_res.must_id == "PD-CH5-011"
    assert valid_res.detail == "Performance claim omits or provides invalid measured result (must be positive number)"

    # Negative twins: unauthorized caller
    _assert_fail(
        evaluate_performance_claim(_valid(), caller_authority=None),
        "PD-CH5-004",
        "Missing or unauthorized caller_authority; actual trust boundary is caller wiring",
    )

    # Negative twins: claim_text empty / whitespace / None
    for bad_text in (None, "", "   "):
        _assert_fail(
            evaluate_performance_claim(_valid(claim_text=bad_text), caller_authority=AUTH),
            "PD-CH5-004",
            "Claim text must be a non-empty string",
        )

    # Negative twins: corpus_digest None / '' / '   ' / 'absent' / 'null'
    for bad_corpus in (None, "", "   ", "absent", "null"):
        _assert_fail(
            evaluate_performance_claim(_valid(corpus_digest=bad_corpus), caller_authority=AUTH),
            "PD-CH5-004",
            "Unsupported latency promise: benchmark corpus or measurement window absent or invalid type",
        )

    # Negative twins: measurement_window None / '' / '   ' / 'absent' / 'null'
    for bad_win in (None, "", "   ", "absent", "null"):
        _assert_fail(
            evaluate_performance_claim(_valid(measurement_window=bad_win), caller_authority=AUTH),
            "PD-CH5-004",
            "Unsupported latency promise: benchmark corpus or measurement window absent or invalid type",
        )

    # Negative twins: unit invalid
    for bad_unit in (None, "", "   ", "absent", "null"):
        _assert_fail(
            evaluate_performance_claim(_valid(unit=bad_unit), caller_authority=AUTH),
            "PD-CH5-011",
            "Performance claim omits measured unit",
        )

    # Negative twins: percentile invalid / missing / out of range
    for bad_p in (None, "absent", "null"):
        _assert_fail(
            evaluate_performance_claim(_valid(percentile=bad_p), caller_authority=AUTH),
            "PD-CH5-011",
            "Performance claim omits percentile declaration",
        )
    _assert_fail(
        evaluate_performance_claim(_valid(percentile="bad"), caller_authority=AUTH),
        "PD-CH5-011",
        "Invalid percentile format: bad",
    )
    for bad_p in (-1, 101, float("nan")):
        _assert_fail(
            evaluate_performance_claim(_valid(percentile=bad_p), caller_authority=AUTH),
            "PD-CH5-011",
            "Percentile value out of range (must be between 0 and 100)",
        )

    # Negative twins: sample_count missing / below minimum / above cap
    _assert_fail(
        evaluate_performance_claim(_valid(sample_count=None), caller_authority=AUTH),
        "PD-CH5-011",
        "Performance claim omits or provides non-integer sample count",
    )
    _assert_fail(
        evaluate_performance_claim(_valid(percentile="p99", sample_count=99), caller_authority=AUTH),
        "PD-CH5-011",
        "Sample count 99 below policy minimum of 100 for p99",
    )
    _assert_fail(
        evaluate_performance_claim(_valid(percentile="p95", sample_count=19), caller_authority=AUTH),
        "PD-CH5-011",
        "Sample count 19 below policy minimum of 20 for p95",
    )
    _assert_fail(
        evaluate_performance_claim(_valid(percentile="p50", sample_count=9), caller_authority=AUTH),
        "PD-CH5-011",
        "Sample count 9 below policy minimum of 10 for p50",
    )
    _assert_fail(
        evaluate_performance_claim(_valid(sample_count=100_001), caller_authority=AUTH),
        "PD-CH5-011",
        "Sample count 100001 exceeds policy maximum cap of 100000",
    )


# =============================================================================
# isolation_claims
# =============================================================================


def test_isolation_claims_all_functions_and_aggregate() -> None:
    # PD-CH4-010
    _assert_fail(evaluate_pd_ch4_010_test_input_write_isolation(["a"], ["b"], authority=None), "PD-CH4-010", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch4_010_test_input_write_isolation(None, ["b"], authority=AUTH), "PD-CH4-010", "Write paths or test input paths omitted")
    _assert_fail(evaluate_pd_ch4_010_test_input_write_isolation(["a"], None, authority=AUTH), "PD-CH4-010", "Write paths or test input paths omitted")
    for w, t in [
        ("a", ["b"]),
        (b"a", ["b"]),
        ([], ["b"]),
        (["a"], "b"),
        (["a"], b"b"),
        (["a"], []),
    ]:
        _assert_fail(evaluate_pd_ch4_010_test_input_write_isolation(w, t, authority=AUTH), "PD-CH4-010", "Write paths and test input paths must be non-empty path sequences (not str/Mapping)")
    _assert_fail(evaluate_pd_ch4_010_test_input_write_isolation(["x", "y"], ["y", "z"], authority=AUTH), "PD-CH4-010", "P6 implementation writes touch paths in bound TestInputSet: ['y']")
    _assert_fail(evaluate_pd_ch4_010_test_input_write_isolation(["x"], ["z"], manifest_unchanged=False, environment_digest_match=True, test_is_green=True, authority=AUTH), "PD-CH4-010", "P7 evidence altered manifest, environment digest mismatch, or test not green")
    _assert_fail(evaluate_pd_ch4_010_test_input_write_isolation(["x"], ["z"], manifest_unchanged=True, environment_digest_match=False, test_is_green=True, authority=AUTH), "PD-CH4-010", "P7 evidence altered manifest, environment digest mismatch, or test not green")
    _assert_fail(evaluate_pd_ch4_010_test_input_write_isolation(["x"], ["z"], manifest_unchanged=True, environment_digest_match=True, test_is_green=False, authority=AUTH), "PD-CH4-010", "P7 evidence altered manifest, environment digest mismatch, or test not green")
    ok10 = evaluate_pd_ch4_010_test_input_write_isolation(["x"], ["z"], manifest_unchanged=True, environment_digest_match=True, test_is_green=True, authority=AUTH)
    assert ok10.state == GateState.SATISFIED
    assert ok10.must_id == "PD-CH4-010"
    assert ok10.detail == "Test input set excluded from writes and evidence manifest matches green run"

    # PD-CH4-014
    _assert_fail(evaluate_pd_ch4_014_authorized_delta_scope(["a"], ["a"], authority=None), "PD-CH4-014", "Caller lacks qualified evaluator authority")
    for obs, aut in [("a", ["a"]), (b"a", ["a"]), ([], ["a"]), (["a"], "a"), (["a"], b"a"), (["a"], [])]:
        _assert_fail(evaluate_pd_ch4_014_authorized_delta_scope(obs, aut, authority=AUTH), "PD-CH4-014", "observed_delta_paths and authorized_write_paths must be non-empty path sequences")
    _assert_fail(evaluate_pd_ch4_014_authorized_delta_scope(["a", "b"], ["a"], green_test_run=True, authority=AUTH), "PD-CH4-014", "Observed delta outside authorized write set: ['b'] (action_result: BLOCKED)")
    _assert_fail(evaluate_pd_ch4_014_authorized_delta_scope(["a"], ["a"], green_test_run=False, authority=AUTH), "PD-CH4-014", "Test run is not green or green_test_run omitted")
    ok14 = evaluate_pd_ch4_014_authorized_delta_scope(["a"], ["a"], green_test_run=True, authority=AUTH)
    assert ok14.state == GateState.SATISFIED
    assert ok14.must_id == "PD-CH4-014"
    assert ok14.detail == "Observed write delta strictly within authorized scope"

    # PD-CH4-016 (covers CF M0074/M0076/M0078 lines 157-159)
    _assert_fail(evaluate_pd_ch4_016_independent_evidence_producers("p1", "p2", authority=None), "PD-CH4-016", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch4_016_independent_evidence_producers("", "p2", authority=AUTH), "PD-CH4-016", "Invalid type or empty value for key 'primary_producer': expected str, got str")
    _assert_fail(evaluate_pd_ch4_016_independent_evidence_producers("p1", "", authority=AUTH), "PD-CH4-016", "Invalid type or empty value for key 'independent_producer': expected str, got str")
    _assert_fail(evaluate_pd_ch4_016_independent_evidence_producers("p1", "p2", is_self_review=1, authority=AUTH), "PD-CH4-016", "Invalid type for boolean key 'is_self_review': expected bool, got int")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch4_016_independent_evidence_producers("p1", "p2", shared_unqualified_adapter=1, authority=AUTH), "PD-CH4-016", "Invalid type for boolean key 'shared_unqualified_adapter': expected bool, got int")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch4_016_independent_evidence_producers("p1", "p1", authority=AUTH), "PD-CH4-016", "Self-review prohibited; identical evidence producer identity 'p1'")
    _assert_fail(evaluate_pd_ch4_016_independent_evidence_producers("p1", "p2", is_self_review=True, authority=AUTH), "PD-CH4-016", "Self-review prohibited; identical evidence producer identity 'p1'")
    _assert_fail(evaluate_pd_ch4_016_independent_evidence_producers("p1", "p2", shared_unqualified_adapter=True, authority=AUTH), "PD-CH4-016", "Shared unqualified adapter cannot produce independent evidence")
    ok16 = evaluate_pd_ch4_016_independent_evidence_producers("p1", "p2", authority=AUTH)
    assert ok16.state == GateState.SATISFIED
    assert ok16.must_id == "PD-CH4-016"
    assert ok16.detail == "Distinct independent evidence producers verified: 'p1' vs 'p2'"

    # PD-CH4-002
    _assert_fail(evaluate_pd_ch4_002_execution_claim_receipt(True, True, "d", authority=None), "PD-CH4-002", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch4_002_execution_claim_receipt(1, True, "d", authority=AUTH), "PD-CH4-002", "has_execution_claim and has_structured_results must be exact booleans")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch4_002_execution_claim_receipt(True, 1, "d", authority=AUTH), "PD-CH4-002", "has_execution_claim and has_structured_results must be exact booleans")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch4_002_execution_claim_receipt(True, False, "d", authority=AUTH), "PD-CH4-002", "Agent says PASS without structured results receipt or raw result digest")
    _assert_fail(evaluate_pd_ch4_002_execution_claim_receipt(True, True, "", authority=AUTH), "PD-CH4-002", "Agent says PASS without structured results receipt or raw result digest")
    _assert_fail(evaluate_pd_ch4_002_execution_claim_receipt(True, True, "   ", authority=AUTH), "PD-CH4-002", "Invalid type or empty value for key 'raw_result_digest': expected str, got str")
    ok02 = evaluate_pd_ch4_002_execution_claim_receipt(True, True, "sha256:abc", authority=AUTH)
    assert ok02.state == GateState.SATISFIED
    assert ok02.must_id == "PD-CH4-002"
    assert ok02.detail == "Execution claim bound to structured results and raw result digest"
    assert evaluate_pd_ch4_002_execution_claim_receipt(False, False, None, authority=AUTH).state == GateState.SATISFIED

    # PD-CH4-005 (covers CF M0130 line 234)
    _assert_fail(evaluate_pd_ch4_005_evidence_freshness_identity("r", "r", target_identity_match=True, authority=None), "PD-CH4-005", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch4_005_evidence_freshness_identity("", "r", target_identity_match=True, authority=AUTH), "PD-CH4-005", "Missing requirement revision digest or evidence requirement digest")
    _assert_fail(evaluate_pd_ch4_005_evidence_freshness_identity("r", "", target_identity_match=True, authority=AUTH), "PD-CH4-005", "Missing requirement revision digest or evidence requirement digest")
    _assert_fail(evaluate_pd_ch4_005_evidence_freshness_identity("r1", "r2", target_identity_match=True, authority=AUTH), "PD-CH4-005", "Changed requirement revision with old green evidence; evidence stale")
    _assert_fail(evaluate_pd_ch4_005_evidence_freshness_identity("r1", "r1", target_identity_match=False, authority=AUTH), "PD-CH4-005", "Changed requirement revision with old green evidence; evidence stale")
    ok05 = evaluate_pd_ch4_005_evidence_freshness_identity("r1", "r1", target_identity_match=True, authority=AUTH)
    assert ok05.state == GateState.SATISFIED
    assert ok05.must_id == "PD-CH4-005"
    assert ok05.detail == "Current receipt matches target, adapter, environment, and freshness floor"

    # PD-CH4-006 (covers CF M0165 line 285)
    _assert_fail(evaluate_pd_ch4_006_canonical_closure_vs_prose(False, authority=None), "PD-CH4-006", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch4_006_canonical_closure_vs_prose(1, authority=AUTH), "PD-CH4-006", "agent_prose_done_claim must be an exact boolean")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch4_006_canonical_closure_vs_prose(True, 1, True, authority=AUTH), "PD-CH4-006", "Invalid type for boolean key 'kernel_obligation_closure': expected bool, got int")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch4_006_canonical_closure_vs_prose(True, True, 1, authority=AUTH), "PD-CH4-006", "Invalid type for boolean key 'has_admissible_evidence': expected bool, got int")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch4_006_canonical_closure_vs_prose(True, False, True, authority=AUTH), "PD-CH4-006", "Agent says done but closure absent; prose cannot waive kernel closure")
    _assert_fail(evaluate_pd_ch4_006_canonical_closure_vs_prose(True, True, False, authority=AUTH), "PD-CH4-006", "Agent says done but closure absent; prose cannot waive kernel closure")
    ok06 = evaluate_pd_ch4_006_canonical_closure_vs_prose(True, True, True, authority=AUTH)
    assert ok06.state == GateState.SATISFIED
    assert ok06.must_id == "PD-CH4-006"
    assert ok06.detail == "Completion derives from kernel-evaluated obligation closure and admissible evidence"
    assert evaluate_pd_ch4_006_canonical_closure_vs_prose(False, None, None, authority=AUTH).state == GateState.SATISFIED

    # Aggregate evaluate_b4_e_gate: non-mapping containing key names kills if-not-isinstance->if-False!
    non_map = evaluate_b4_e_gate("implementation_write_paths test_input_paths observed_delta_paths primary_producer has_execution_claim requirement_revision_digest agent_prose_done_claim", authority=AUTH)  # type: ignore[arg-type]
    assert non_map["PD-CH4-010"].detail == "Payload missing write isolation paths"
    empty = evaluate_b4_e_gate({}, authority=AUTH)
    _assert_fail(empty["PD-CH4-010"], "PD-CH4-010", "Payload missing write isolation paths")
    _assert_fail(empty["PD-CH4-014"], "PD-CH4-014", "Payload missing delta scope paths")
    _assert_fail(empty["PD-CH4-016"], "PD-CH4-016", "Payload missing evidence producers keys")
    _assert_fail(empty["PD-CH4-002"], "PD-CH4-002", "Payload missing execution claim receipt keys")
    _assert_fail(empty["PD-CH4-005"], "PD-CH4-005", "Payload missing requirement revision digest keys")
    _assert_fail(empty["PD-CH4-006"], "PD-CH4-006", "Payload missing required key: agent_prose_done_claim")

    # Single-key presence exercises `or`, `and`, and default False paths
    single = evaluate_b4_e_gate(
        {
            "implementation_write_paths": ["a"],
            "observed_delta_paths": ["a"],
            "primary_producer": "p1",
            "has_execution_claim": True,
            "requirement_revision_digest": "r1",
            "agent_prose_done_claim": True,
        },
        authority=AUTH,
    )
    assert single["PD-CH4-010"].detail == "Payload missing write isolation paths"
    assert single["PD-CH4-014"].detail == "observed_delta_paths and authorized_write_paths must be non-empty path sequences"
    assert single["PD-CH4-016"].detail == "Invalid type or empty value for key 'independent_producer': expected str, got NoneType"
    assert single["PD-CH4-002"].detail == "Agent says PASS without structured results receipt or raw result digest"
    assert single["PD-CH4-005"].detail == "Missing requirement revision digest or evidence requirement digest"
    assert single["PD-CH4-006"].detail == "Agent says done but closure absent; prose cannot waive kernel closure"
    # Verify default False & explicit True forwarding for is_self_review/shared_unqualified_adapter/kernel_obligation_closure/has_admissible_evidence
    assert evaluate_b4_e_gate({"primary_producer": "p1", "independent_producer": "p2"}, authority=AUTH)["PD-CH4-016"].state == GateState.SATISFIED
    assert evaluate_b4_e_gate({"primary_producer": "p1", "independent_producer": "p2", "is_self_review": True}, authority=AUTH)["PD-CH4-016"].state == GateState.MISSING
    assert evaluate_b4_e_gate({"primary_producer": "p1", "independent_producer": "p2", "shared_unqualified_adapter": True}, authority=AUTH)["PD-CH4-016"].state == GateState.MISSING
    assert evaluate_b4_e_gate({"agent_prose_done_claim": True, "has_admissible_evidence": True}, authority=AUTH)["PD-CH4-006"].state == GateState.MISSING
    assert evaluate_b4_e_gate({"agent_prose_done_claim": True, "kernel_obligation_closure": True}, authority=AUTH)["PD-CH4-006"].state == GateState.MISSING
    assert evaluate_b4_e_gate({"has_execution_claim": True, "raw_result_digest": "sha256:a"}, authority=AUTH)["PD-CH4-002"].state == GateState.MISSING

    # Alternate single-key presence
    single2 = evaluate_b4_e_gate(
        {
            "authorized_write_paths": ["a"],
            "independent_producer": "p2",
            "has_structured_results": True,
            "evidence_requirement_digest": "r1",
        },
        authority=AUTH,
    )
    assert single2["PD-CH4-014"].detail == "observed_delta_paths and authorized_write_paths must be non-empty path sequences"
    assert single2["PD-CH4-016"].detail == "Invalid type or empty value for key 'primary_producer': expected str, got NoneType"
    assert single2["PD-CH4-002"].state == GateState.SATISFIED
    assert single2["PD-CH4-005"].detail == "Missing requirement revision digest or evidence requirement digest"

    # Full satisfied payload
    full = evaluate_b4_e_gate(
        {
            "implementation_write_paths": ["src/a.py"],
            "test_input_paths": ["tests/t.py"],
            "manifest_unchanged": True,
            "environment_digest_match": True,
            "test_is_green": True,
            "observed_delta_paths": ["src/a.py"],
            "authorized_write_paths": ["src/a.py"],
            "green_test_run": True,
            "primary_producer": "p1",
            "independent_producer": "p2",
            "has_execution_claim": True,
            "has_structured_results": True,
            "raw_result_digest": "sha256:abc",
            "requirement_revision_digest": "r1",
            "evidence_requirement_digest": "r1",
            "target_identity_match": True,
            "agent_prose_done_claim": True,
            "kernel_obligation_closure": True,
            "has_admissible_evidence": True,
        },
        authority=AUTH,
    )
    assert set(full.keys()) == {"PD-CH4-010", "PD-CH4-014", "PD-CH4-016", "PD-CH4-002", "PD-CH4-005", "PD-CH4-006"}
    assert all(v.state == GateState.SATISFIED for v in full.values())
