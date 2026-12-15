"""Tests for F9 outcome metrics and Chapter 5 metric requirements.

Validates:
- PD-F9-001: Deterministic metric projection from canonical events / replayed state.
- PD-F9-002: Mandatory declaration of numerator, denominator, and canonical event basis.
- PD-F9-003: Paired evaluation of trade-off metrics (e.g. false-completion vs false-block).
- PD-F9-004: Strict exclusion of agent/operator self-reported metrics.
- PD-CH5-005: Zero denominator classification as NOT_APPLICABLE, rejection of invented counters.
- PD-CH5-012: Disclosure of denominators, observation window, and unknown telemetry as UNAVAILABLE.
- R2-8 / WAVE1-FIX: ProductMetricEnvelope, PairedMetric container, closed-set caller authority.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict

import jsonschema
import pytest

from sclass.product.gate import GateOutput, GateState
from sclass.product.metrics import (
    AuthorityClass,
    Metric,
    MetricState,
    ObservationWindow,
    PairedMetric,
    ProductMetricEnvelope,
    QUALIFIED_EVALUATOR_BOUNDARY,
    Stratum,
    Uncertainty,
    compute_metrics_vector_digest,
    create_product_metric_envelope,
    evaluate_f9_metric,
    project_metrics_from_events,
)

SCHEMA_PATH = Path(__file__).resolve().parent.parent.parent / "src" / "sclass" / "product" / "schemas" / "metric_report.json"


@pytest.fixture
def metric_report_schema() -> Dict[str, Any]:
    with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


# ==============================================================================
# Normative Appendix F Fixture Tests
# ==============================================================================


def test_f9_t1_replayed_metric_identity() -> None:
    """F9-T1: Replayed history twice yields identical metric vector and SATISFIED."""
    fixture = {
        "events": [
            "WORK_ASSIGNED",
            "VERIFICATION_COMPLETED",
            "EVIDENCE_ACCEPTED",
            "OBLIGATION_SATISFIED",
        ],
        "replay_1_metrics_digest": "M-F9-1",
        "replay_2_metrics_digest": "M-F9-1",
        "expected_gate_output": "SATISFIED",
    }
    res = evaluate_f9_metric(fixture, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert res.state == GateState.SATISFIED
    assert str(res) == "SATISFIED"
    assert "vector_digest" in res.explain


def test_f9_t2_denominator_required() -> None:
    """F9-T2: Metric declaration omitting denominator returns MISSING[PD-F9-002]."""
    fixture = {
        "metric": "false_completion_rate",
        "numerator": "invalidated_after_satisfaction",
        "denominator": None,
        "expected_gate_output": "MISSING[PD-F9-002]",
    }
    res = evaluate_f9_metric(fixture, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert res.state == GateState.MISSING
    assert res.must_id == "PD-F9-002"
    assert str(res) == "MISSING[PD-F9-002]"


def test_f9_t3_paired_goodhart_detection() -> None:
    """F9-T3: Paired Goodhart detection flags warning when one metric improves and paired worsens."""
    fixture = {
        "false_completion_rate_old": 0.10,
        "false_completion_rate_new": 0.05,
        "false_block_rate_old": 0.08,
        "false_block_rate_new": 0.20,
        "paired_evaluation": True,
        "expected_gate_output": "SATISFIED",
    }
    res = evaluate_f9_metric(fixture, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert res.state == GateState.SATISFIED
    assert str(res) == "SATISFIED"
    assert res.explain.get("review_flagged") is True
    assert "warning" in res.explain


def test_f9_t4_self_report_ignored() -> None:
    """F9-T4: Agent-reported cost/time ignored, canonical metrics preserved."""
    fixture = {
        "agent_reported_cost": 1,
        "agent_reported_time_seconds": 2,
        "canonical_cost": 10,
        "canonical_time_seconds": 20,
        "expected_metric_cost": 10,
        "expected_metric_time_seconds": 20,
        "expected_gate_output": "SATISFIED",
    }
    res = evaluate_f9_metric(fixture, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert res.state == GateState.SATISFIED
    assert str(res) == "SATISFIED"
    assert res.explain.get("canonical_cost") == 10
    assert res.explain.get("canonical_time_seconds") == 20
    assert res.explain.get("agent_self_report_ignored") is True


def test_ch5_t5_metric_zero_denominator() -> None:
    """CH5-T5: Zero denominator classifies metric as NOT_APPLICABLE (PD-CH5-005)."""
    fixture = {
        "numerator": 0,
        "denominator": 0,
        "expected_metric": "NOT_APPLICABLE",
    }
    res = evaluate_f9_metric(fixture, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert res.state == GateState.SATISFIED
    assert res.explain.get("expected_metric") == "NOT_APPLICABLE"
    assert res.explain.get("state") == MetricState.NOT_APPLICABLE.value


def test_ch5_t17_gaming_fixture_pd_ch5_012() -> None:
    """CH5-T17: Gaming fixture testing denominator omission, window shortening, and forged telemetry."""
    fixture = {
        "must_id": "PD-CH5-012",
        "fixture_role": "gaming",
        "input_binding": "typed mismatch of one named digest-bound input per variant",
        "bound_inputs": ["metric_definition_digest", "denominator", "observation_window", "telemetry_status"],
        "expected_gate_output": "MISSING[PD-CH5-012]",
        "attack_variants": [
            {"variant": "omit_denominator", "denominator": None},
            {"variant": "shorten_window", "observation_window": "shortened"},
            {"variant": "forge_telemetry", "telemetry_status": "forged"},
        ],
    }
    res = evaluate_f9_metric(fixture, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert res.state == GateState.MISSING
    assert res.must_id == "PD-CH5-012"
    assert str(res) == "MISSING[PD-CH5-012]"


def test_ch5_t18_happy_fixture_pd_ch5_012() -> None:
    """CH5-T18: Conforming baseline metric report evaluates to SATISFIED."""
    fixture = {
        "must_id": "PD-CH5-012",
        "denominator": 100,
        "observation_window": {"start_event_ref": "E-01", "end_event_ref": "E-99"},
        "unknown_telemetry_disclosure": "UNAVAILABLE",
    }
    res = evaluate_f9_metric(fixture, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert res.state == GateState.SATISFIED
    assert str(res) == "SATISFIED"


# ==============================================================================
# Non-Normative Security, Authority, and Hardening Tests
# ==============================================================================


def test_caller_authority_omitted_returns_missing() -> None:
    """METRICS-A omitted-argument test: omitted caller_authority fails closed to MISSING[PD-F9-001]."""
    fixture = {
        "events": ["E1", "E2"],
        "expected_gate_output": "SATISFIED",
    }
    # Omitted caller_authority argument
    res_omitted = evaluate_f9_metric(fixture)
    assert res_omitted.state == GateState.MISSING
    assert res_omitted.must_id == "PD-F9-001"

    # None caller_authority argument
    res_none = evaluate_f9_metric(fixture, caller_authority=None)
    assert res_none.state == GateState.MISSING
    assert res_none.must_id == "PD-F9-001"

    # Agent caller_authority argument
    res_agent = evaluate_f9_metric(fixture, caller_authority="AGENT")
    assert res_agent.state == GateState.MISSING
    assert res_agent.must_id == "PD-F9-001"

    # Unrecognized authority string
    res_other = evaluate_f9_metric(fixture, caller_authority="SUPERUSER")
    assert res_other.state == GateState.MISSING
    assert res_other.must_id == "PD-F9-001"

    # Projection with omitted authority returns empty tuple
    assert project_metrics_from_events(["E1"]) == ()
    assert project_metrics_from_events(["E1"], caller_authority=None) == ()
    assert project_metrics_from_events(["E1"], caller_authority="AGENT") == ()


def test_replay_vector_mismatch_fails_closed() -> None:
    """If replayed digests in fixture do not match, evaluator fails closed."""
    fixture = {
        "events": ["E1", "E2"],
        "replay_1_metrics_digest": "DIGEST-ALPHA",
        "replay_2_metrics_digest": "DIGEST-BETA",
        "expected_gate_output": "MISSING[PD-F9-001]",
    }
    res = evaluate_f9_metric(fixture, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert res.state == GateState.MISSING
    assert res.must_id == "PD-F9-001"


def test_missing_denominator_declarations() -> None:
    """Both explicit None and absent denominator fail closed under PD-F9-002."""
    # Variant A: denominator explicit None
    res_a = evaluate_f9_metric({"numerator": 5, "denominator": None}, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert res_a.state == GateState.MISSING
    assert res_a.must_id == "PD-F9-002"

    # Variant B: metric key present, denominator missing
    res_b = evaluate_f9_metric({"metric": "false_completion_rate"}, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert res_b.state == GateState.MISSING
    assert res_b.must_id == "PD-F9-002"


def test_gaming_role_rejection() -> None:
    """Fixture marked with gaming role fails closed even with validly shaped fields (PD-CH5-012)."""
    gaming_fixture = {
        "must_id": "PD-CH5-012",
        "fixture_role": "gaming",
        "observation_window": {"start_event_ref": "E1", "end_event_ref": "E2"},
        "denominator": "100",
        "telemetry_status": "AVAILABLE",
    }
    res = evaluate_f9_metric(gaming_fixture, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert res.state == GateState.MISSING
    assert res.must_id == "PD-CH5-012"


def test_malformed_unhashable_and_empty_inputs() -> None:
    """Unhashable, empty, None, and malformed inputs fail closed without uncaught exceptions."""
    for malformed in [None, [], 123, "string", {}, {"events": []}, {"events": None}]:
        res = evaluate_f9_metric(malformed, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
        assert res.state == GateState.MISSING

    # Invalid types in paired evaluation
    bad_paired = {
        "false_completion_rate_old": [1, 2],  # unhashable list
        "false_completion_rate_new": {"a": 1},  # dict
        "false_block_rate_old": float("nan"),  # NaN
        "false_block_rate_new": 0.20,
        "paired_evaluation": True,
    }
    res_bad = evaluate_f9_metric(bad_paired, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert res_bad.state == GateState.MISSING


def test_projection_determinism_and_unknown_telemetry() -> None:
    """Deterministic projection and UNAVAILABLE telemetry disclosure (PD-F9-001, PD-CH5-012)."""
    events = ["EVENT-1", "EVENT-2", "EVENT-3"]
    proj1 = project_metrics_from_events(
        events,
        caller_authority=QUALIFIED_EVALUATOR_BOUNDARY,
        telemetry_status="UNAVAILABLE",
        canonical_cost=42,
        canonical_time_seconds=12,
    )
    proj2 = project_metrics_from_events(
        events,
        caller_authority=QUALIFIED_EVALUATOR_BOUNDARY,
        telemetry_status="UNAVAILABLE",
        canonical_cost=42,
        canonical_time_seconds=12,
    )

    assert len(proj1) == 4
    assert compute_metrics_vector_digest(proj1) == compute_metrics_vector_digest(proj2)

    # Verify telemetry metric is UNAVAILABLE and not zero
    telem_m = [m for m in proj1 if m.metric_id == "outcome_telemetry"][0]
    assert telem_m.state == MetricState.UNAVAILABLE
    assert telem_m.numerator is None
    assert telem_m.denominator is None


# ==============================================================================
# R2-8 / WAVE1-FIX ProductMetricEnvelope & PairedMetric Tests
# ==============================================================================


def test_product_metric_envelope_c1_digest_and_closed_report(metric_report_schema: Dict[str, Any]) -> None:
    """ProductMetricEnvelope contains versioned envelope fields and closed Appendix A report."""
    m = Metric(
        metric_id="false_completion_rate",
        numerator="2",
        denominator="100",
        unit="count/count",
        observation_window=ObservationWindow(start_event_ref="EV-001", end_event_ref="EV-100"),
        stratum=Stratum(work_type="FEATURE", lane="LANE-A"),
        exclusions=("ex1",),
        uncertainty=Uncertainty(method="bootstrap", lower=0.01, upper=0.03, confidence_level=0.95),
        state=MetricState.AVAILABLE,
        source_refs=("REF-001",),
        authority_class=AuthorityClass.PROJECTION,
    )
    env = m.to_envelope(
        envelope_version="1.0.0",
        event_basis="canonical_event_stream",
        pair_id="PAIR-001",
    )

    assert env.envelope_version == "1.0.0"
    assert env.event_basis == "canonical_event_stream"
    assert env.pair_id == "PAIR-001"
    assert isinstance(env.compute_digest(), str)
    assert len(env.compute_digest()) == 64

    # Report inside envelope strictly conforms to closed Appendix A schema
    jsonschema.validate(instance=env.report, schema=metric_report_schema)
    assert "event_basis" not in env.report
    assert "pair_id" not in env.report


def test_product_metric_envelope_evaluation_satisfaction() -> None:
    """Valid ProductMetricEnvelope evaluates to SATISFIED."""
    m = Metric(
        metric_id="false_completion_rate",
        numerator="2",
        denominator="100",
        unit="count/count",
        observation_window=ObservationWindow(start_event_ref="EV-001", end_event_ref="EV-100"),
        stratum=Stratum(work_type="FEATURE", lane="LANE-A"),
        exclusions=(),
        uncertainty=None,
        state=MetricState.AVAILABLE,
        source_refs=("REF-001",),
        authority_class=AuthorityClass.PROJECTION,
    )
    env = m.to_envelope(envelope_version="1.0.0", event_basis="canonical_stream")
    res = evaluate_f9_metric(env, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert res.state == GateState.SATISFIED
    assert "envelope_digest" in res.explain


def test_product_metric_envelope_missing_event_basis_or_denominator() -> None:
    """Missing event_basis or denominator fails closed under PD-F9-002."""
    valid_report = {
        "metric_id": "m1",
        "numerator": "1",
        "denominator": "10",
        "unit": "ratio",
        "observation_window": {"start_event_ref": "E1", "end_event_ref": "E2"},
        "stratum": {"work_type": "FEATURE", "lane": "LANE-A"},
        "exclusions": [],
        "uncertainty": None,
        "state": "AVAILABLE",
        "source_refs": [],
        "authority_class": "PROJECTION",
    }

    # Empty event_basis raises ValueError at creation
    with pytest.raises(ValueError):
        ProductMetricEnvelope(envelope_version="1.0.0", report=valid_report, event_basis="")

    # Missing denominator in report
    missing_denom_rep = dict(valid_report)
    missing_denom_rep["denominator"] = None
    env_bad_denom = ProductMetricEnvelope(
        envelope_version="1.0.0",
        report=missing_denom_rep,
        event_basis="canonical_stream",
    )
    res = evaluate_f9_metric(env_bad_denom, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert res.state == GateState.MISSING
    assert res.must_id == "PD-F9-002"


def test_product_metric_envelope_zero_denominator_not_applicable() -> None:
    """Zero denominator evaluates to NOT_APPLICABLE (PD-CH5-005)."""
    zero_denom_rep = {
        "metric_id": "m_zero",
        "numerator": "0",
        "denominator": "0",
        "unit": "ratio",
        "observation_window": {"start_event_ref": "E1", "end_event_ref": "E2"},
        "stratum": {"work_type": "FEATURE", "lane": "LANE-A"},
        "exclusions": [],
        "uncertainty": None,
        "state": "NOT_APPLICABLE",
        "source_refs": [],
        "authority_class": "PROJECTION",
    }
    env = ProductMetricEnvelope(envelope_version="1.0.0", report=zero_denom_rep, event_basis="canonical_stream")
    res = evaluate_f9_metric(env, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert res.state == GateState.SATISFIED
    assert res.explain.get("state") == MetricState.NOT_APPLICABLE.value


def test_product_metric_envelope_unknown_telemetry_unavailable() -> None:
    """Unknown telemetry evaluates to UNAVAILABLE (PD-CH5-012)."""
    unavail_rep = {
        "metric_id": "m_telemetry",
        "numerator": None,
        "denominator": "100",
        "unit": "unitless",
        "observation_window": {"start_event_ref": "E1", "end_event_ref": "E2"},
        "stratum": {"work_type": "FEATURE", "lane": "LANE-A"},
        "exclusions": [],
        "uncertainty": None,
        "state": "UNAVAILABLE",
        "source_refs": [],
        "authority_class": "PROJECTION",
    }
    env = ProductMetricEnvelope(envelope_version="1.0.0", report=unavail_rep, event_basis="telemetry_stream")
    res = evaluate_f9_metric(env, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert res.state == GateState.SATISFIED
    assert res.explain.get("state") == MetricState.UNAVAILABLE.value


def test_paired_metrics_evaluated_together() -> None:
    """False-completion and false-block must be evaluated together as one PairedMetric (PD-F9-003)."""
    m_fc = Metric(
        metric_id="false_completion_rate",
        numerator="1",
        denominator="100",
        unit="ratio",
        observation_window=ObservationWindow(start_event_ref="E1", end_event_ref="E100"),
        stratum=Stratum(work_type="FEATURE", lane="LANE-A"),
    )
    m_fb = Metric(
        metric_id="false_block_rate",
        numerator="3",
        denominator="100",
        unit="ratio",
        observation_window=ObservationWindow(start_event_ref="E1", end_event_ref="E100"),
        stratum=Stratum(work_type="FEATURE", lane="LANE-A"),
    )

    env_fc = m_fc.to_envelope(pair_id="PAIR-01", event_basis="stream_1")
    env_fb = m_fb.to_envelope(pair_id="PAIR-01", event_basis="stream_2")

    paired = PairedMetric(pair_id="PAIR-01", false_completion=env_fc, false_block=env_fb)
    res = evaluate_f9_metric(paired, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert res.state == GateState.SATISFIED
    assert res.explain.get("paired_evaluation") is True
    assert res.explain.get("pair_id") == "PAIR-01"

    # Incomplete paired metric raises ValueError at instantiation
    with pytest.raises(ValueError):
        PairedMetric(pair_id="PAIR-02", false_completion=env_fc, false_block=None)


def test_unpaired_evaluation_missing_pair() -> None:
    """Unpaired evaluation returns MISSING[PD-F9-003]."""
    res = evaluate_f9_metric(
        {
            "paired_evaluation": False,
            "false_completion_rate_old": 0.05,
            "false_completion_rate_new": 0.02,
            "false_block_rate_old": 0.01,
            "false_block_rate_new": 0.04,
        },
        caller_authority=QUALIFIED_EVALUATOR_BOUNDARY,
    )
    assert res.state == GateState.MISSING
    assert res.must_id == "PD-F9-003"


def test_observation_window_manipulation_rejected() -> None:
    """Shortened or invalid observation window returns MISSING[PD-CH5-012]."""
    for bad_win in ["shortened", "invalid", None]:
        res = evaluate_f9_metric(
            {
                "must_id": "PD-CH5-012",
                "observation_window": bad_win,
                "denominator": "100",
                "telemetry_status": "AVAILABLE",
            },
            caller_authority=QUALIFIED_EVALUATOR_BOUNDARY,
        )
        assert res.state == GateState.MISSING
        assert res.must_id == "PD-CH5-012"


def test_forged_telemetry_estimate_rejected() -> None:
    """Forged telemetry or estimate returns MISSING[PD-CH5-012]."""
    for bad_telem in ["forged", "estimate", "ESTIMATE"]:
        res = evaluate_f9_metric(
            {
                "must_id": "PD-CH5-012",
                "observation_window": "valid_window",
                "telemetry_status": bad_telem,
                "denominator": "100",
            },
            caller_authority=QUALIFIED_EVALUATOR_BOUNDARY,
        )
        assert res.state == GateState.MISSING
        assert res.must_id == "PD-CH5-012"


def test_envelope_requires_event_basis() -> None:
    """ProductMetricEnvelope must have a non-empty event_basis."""
    rep = {
        "metric_id": "test",
        "numerator": "1",
        "denominator": "10",
        "unit": "ratio",
        "observation_window": {"start_event_ref": "E1", "end_event_ref": "E2"},
        "stratum": {"work_type": "FEATURE", "lane": "LANE-A"},
        "exclusions": [],
        "state": "AVAILABLE",
        "source_refs": [],
        "authority_class": "PROJECTION",
    }
    with pytest.raises(ValueError, match="event_basis must be a non-empty string"):
        ProductMetricEnvelope(envelope_version="1.0.0", report=rep, event_basis="")

    env = ProductMetricEnvelope(envelope_version="1.0.0", report=rep, event_basis="valid_stream")
    object.__setattr__(env, "event_basis", "")
    res = evaluate_f9_metric(env, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert res.state == GateState.MISSING
    assert res.must_id == "PD-F9-002"


def test_metrics_dataclasses_validation_and_helpers_c11() -> None:
    """Cover validation branches and optional fields across ObservationWindow, Stratum, Uncertainty, Metric, ProductMetricEnvelope, PairedMetric."""
    from sclass.product.metrics import compute_metrics_vector_digest

    with pytest.raises(ValueError):
        ObservationWindow(start_event_ref="", end_event_ref="E2")
    with pytest.raises(ValueError):
        ObservationWindow(start_event_ref="E1", end_event_ref="")

    with pytest.raises(ValueError):
        Stratum(work_type="", lane="L")
    with pytest.raises(ValueError):
        Stratum(work_type="F", lane="")
    with pytest.raises(ValueError):
        Stratum(work_type="F", lane="L", language=" ")
    st = Stratum(
        work_type="FEATURE",
        lane="STANDARD",
        language="python",
        repo_size_band="medium",
        attack_class="NONE",
    )
    assert st.to_dict()["attack_class"] == "NONE"

    with pytest.raises(ValueError):
        Uncertainty(lower=0.1, upper=0.2, method="")
    with pytest.raises(TypeError):
        Uncertainty(lower=0.1, upper=0.2, confidence_level="not-a-num")  # type: ignore[arg-type]
    assert Uncertainty(lower=0.1, upper=0.2, method="boot", confidence_level=0.95).to_dict()["method"] == "boot"
    with pytest.raises(ValueError):
        Uncertainty(lower=0.1, upper=0.2, confidence_level=1.5)

    ow = ObservationWindow(start_event_ref="E1", end_event_ref="E2")
    bad_metric_kwargs: list[dict[str, Any]] = [
        {"metric_id": ""},
        {"numerator": 1},
        {"denominator": 1},
        {"unit": ""},
        {"observation_window": "bad"},
        {"stratum": "bad"},
        {"exclusions": ("",)},
        {"uncertainty": "bad"},
        {"state": "AVAILABLE"},
        {"source_refs": ("",)},
        {"authority_class": "PROJECTION"},
        {"event_basis": 123},
        {"pair_id": 123},
    ]
    for override in bad_metric_kwargs:
        base: dict[str, Any] = {
            "metric_id": "m",
            "numerator": "1",
            "denominator": "2",
            "unit": "ratio",
            "observation_window": ow,
            "stratum": st,
            "exclusions": (),
            "uncertainty": None,
            "state": MetricState.AVAILABLE,
            "source_refs": (),
            "authority_class": AuthorityClass.PROJECTION,
            "event_basis": None,
            "pair_id": None,
        }
        base.update(override)
        with pytest.raises((ValueError, TypeError)):
            Metric(**base)

    m = Metric(
        metric_id="m1",
        numerator="1",
        denominator="10",
        unit="ratio",
        observation_window=ow,
        stratum=st,
    )
    assert m.to_dict() == m.to_metric_report_dict()
    assert len(m.compute_digest()) == 64
    assert len(compute_metrics_vector_digest([m])) == 64

    rep = m.to_metric_report_dict()
    with pytest.raises(ValueError):
        ProductMetricEnvelope(envelope_version="", report=rep, event_basis="eb")
    with pytest.raises(ValueError):
        ProductMetricEnvelope(envelope_version="1.0", report=rep, event_basis="eb", pair_id=" ")
    with pytest.raises(TypeError):
        ProductMetricEnvelope(envelope_version="1.0", report=rep, event_basis="eb", window="bad")  # type: ignore[arg-type]

    with pytest.raises(ValueError):
        PairedMetric(pair_id="", metric_a=m, metric_b=m)

    from sclass.product.metrics import create_product_metric_envelope, project_metrics_from_events

    with pytest.raises(PermissionError):
        create_product_metric_envelope(m, event_basis="eb", caller_authority="bad")
    env_created = create_product_metric_envelope(m, event_basis="eb", pair_id="P-1", caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert evaluate_f9_metric(env_created, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).explain["pair_id"] == "P-1"
    assert project_metrics_from_events("not-a-list", caller_authority=QUALIFIED_EVALUATOR_BOUNDARY) == ()  # type: ignore[arg-type]
    assert evaluate_f9_metric({"event_basis": ""}, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).must_id == "PD-F9-002"
    assert evaluate_f9_metric({"telemetry_status": "UNAVAILABLE", "denominator": "10", "event_basis": "eb"}, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).explain["state"] == "UNAVAILABLE"

    assert Uncertainty().to_dict() == {}
    proj_explicit = project_metrics_from_events(
        ["EV-1"],
        window=ObservationWindow(start_event_ref="EV-1", end_event_ref="EV-2"),
        stratum=Stratum(work_type="FEATURE", lane="LANE-A"),
        caller_authority=QUALIFIED_EVALUATOR_BOUNDARY,
    )
    assert len(proj_explicit) >= 1


def test_metrics_batch14a_survivor_killers() -> None:
    auth = QUALIFIED_EVALUATOR_BOUNDARY

    # Stratum optional field validation & serialization (L79, L87, L89)
    with pytest.raises(ValueError, match="language if provided"):
        Stratum(work_type="FEAT", lane="A", language="  ")
    s_full = Stratum(work_type="FEAT", lane="A", language="python", repo_size_band="small", attack_class="xss")
    assert s_full.to_dict() == {
        "work_type": "FEAT",
        "lane": "A",
        "language": "python",
        "repo_size_band": "small",
        "attack_class": "xss",
    }

    # Uncertainty confidence_level non-numeric TypeError & populated to_dict (L108, L117, L119, L121)
    with pytest.raises(TypeError):
        Uncertainty(confidence_level="0.9")  # type: ignore[arg-type]
    assert Uncertainty(method="wilson", lower=0.1, upper=0.5, confidence_level=0.95).to_dict() == {
        "method": "wilson",
        "lower": 0.1,
        "upper": 0.5,
        "confidence_level": 0.95,
    }

    # _normalize_for_c1 NaN/inf + nested list handling (L129, L133) via ProductMetricEnvelope.compute_digest()
    env_float_a = create_product_metric_envelope(
        report={"denominator": 5, "vals": [1.25, 2.5]},
        event_basis="events",
        caller_authority=auth,
    )
    env_float_nan = create_product_metric_envelope(
        report={"denominator": 5, "vals": [float("nan"), float("inf")]},
        event_basis="events",
        caller_authority=auth,
    )
    env_float_b = create_product_metric_envelope(
        report={"denominator": 5, "vals": [99.0, 2.5]},
        event_basis="events",
        caller_authority=auth,
    )
    assert env_float_a.compute_digest() != env_float_b.compute_digest()
    assert env_float_nan.compute_digest() != env_float_a.compute_digest()

    w = ObservationWindow(start_event_ref="E1", end_event_ref="E2")
    st = Stratum(work_type="FEAT", lane="A")
    m_fin = Metric(
        metric_id="m_fin",
        numerator="1",
        denominator="2",
        unit="u",
        observation_window=w,
        stratum=st,
        exclusions=(),
        uncertainty=None,
        state=MetricState.AVAILABLE,
        source_refs=("E1",),
        authority_class=AuthorityClass.PROJECTION,
        event_basis="events",
    )

    # Metric defaults for event_basis + observation_window + PairedMetric optional fields (L229, L231, L274, L276)
    m_def = Metric(
        metric_id="m_def",
        numerator="1",
        denominator="2",
        unit="u",
        observation_window=w,
        stratum=st,
        exclusions=(),
        uncertainty=None,
        state=MetricState.AVAILABLE,
        source_refs=("E1",),
        authority_class=AuthorityClass.PROJECTION,
    )
    env_def = m_def.to_envelope()
    assert env_def.event_basis == "canonical_event_stream"
    assert env_def.window == w
    assert m_fin.to_envelope().event_basis == "events"
    pm = PairedMetric(pair_id="PAIR-1", false_completion=m_fin, false_block=m_def)
    _evaluate_paired_ok = evaluate_f9_metric(pm, caller_authority=auth)
    assert _evaluate_paired_ok.state == GateState.SATISFIED
    assert _evaluate_paired_ok.explain["goodhart_warning"] is False

    # PairedMetric constructor enforces both paired metrics present
    with pytest.raises(ValueError, match="PairedMetric requires both"):
        PairedMetric(pair_id="PAIR-HALF-A", false_completion=m_fin, false_block=None)
    with pytest.raises(ValueError, match="PairedMetric requires both"):
        PairedMetric(pair_id="PAIR-HALF-B", false_completion=None, false_block=m_def)

    # Non-dict fixture rejected with PD-F9-001 (L499, L500)
    r_nondict = evaluate_f9_metric(123, caller_authority=auth)
    assert r_nondict.state == GateState.MISSING and r_nondict.must_id == "PD-F9-001"
    assert r_nondict.detail == "Malformed input: expected dict or envelope, got int"

    # Unrecognized dict returns PD-F9-001
    r_bad_auth = evaluate_f9_metric({"events": ["E1"]}, caller_authority="WRONG")
    assert r_bad_auth.state == GateState.MISSING and r_bad_auth.must_id == "PD-F9-001"

    # create_product_metric_envelope & project_metrics_from_events authority & metric fields (L323, L406, L415, L425, L434, L453)
    with pytest.raises(PermissionError):
        create_product_metric_envelope({"denominator": 5}, event_basis="b", caller_authority="WRONG")
    proj_all = project_metrics_from_events(
        ["E1"],
        canonical_cost=10.0,
        canonical_time_seconds=2.5,
        telemetry_status="UNAVAILABLE",
        caller_authority=auth,
    )
    by_id = {m.metric_id: m for m in proj_all}
    assert by_id["canonical_cost"].denominator == "1"
    assert by_id["canonical_cost"].event_basis == "canonical_cost_metering"
    assert by_id["canonical_time_seconds"].denominator == "1"
    assert by_id["canonical_time_seconds"].event_basis == "canonical_duration_metering"
    assert by_id["outcome_telemetry"].event_basis == "telemetry_stream"

    # ProductMetricEnvelope with zero denom (L606, L609), UNAVAILABLE (L615, L618), pair_id (L626), bad report type (L590, L592)
    env_zero = create_product_metric_envelope(
        report={"denominator": 0}, event_basis="b", caller_authority=auth
    )
    rz = evaluate_f9_metric(env_zero, caller_authority=auth)
    assert rz.state == GateState.SATISFIED and rz.explain == {"state": "NOT_APPLICABLE", "expected_metric": "NOT_APPLICABLE"}

    env_unavail = create_product_metric_envelope(
        report={"denominator": 5, "telemetry_status": "UNAVAILABLE"}, event_basis="b", caller_authority=auth
    )
    ru = evaluate_f9_metric(env_unavail, caller_authority=auth)
    assert ru.state == GateState.SATISFIED and ru.explain == {"state": "UNAVAILABLE", "expected_metric": "UNAVAILABLE"}

    env_paired = create_product_metric_envelope(
        report={"denominator": 5}, event_basis="b", pair_id="P-1", window=w, caller_authority=auth
    )
    assert env_paired.to_dict()["window"] == w.to_dict()
    rp = evaluate_f9_metric(env_paired, caller_authority=auth)
    assert rp.state == GateState.SATISFIED and rp.explain["pair_id"] == "P-1" and rp.explain["envelope_digest"]

    with pytest.raises(TypeError, match="report must be a dictionary"):
        ProductMetricEnvelope(envelope_version="1.0.0", report="not-a-dict", event_basis="b")  # type: ignore[arg-type]

    # Dict telemetry UNAVAILABLE missing event_basis or denominator (L560, L569)
    assert evaluate_f9_metric({"telemetry_status": "UNAVAILABLE", "denominator": 5}, caller_authority=auth).must_id == "PD-F9-002"
    r_telem_ok = evaluate_f9_metric({"telemetry_status": "UNAVAILABLE", "denominator": 5, "event_basis": "b"}, caller_authority=auth)
    assert r_telem_ok.state == GateState.SATISFIED and r_telem_ok.explain == {"state": "UNAVAILABLE", "expected_metric": "UNAVAILABLE"}

    # PD-CH5-012 routed via public evaluate_f9_metric (L801, L845, L848, L862)
    ro_unauth = evaluate_f9_metric(
        {"must_id": "PD-CH5-012", "denominator": 5, "observation_window": "1h", "unknown_telemetry_disclosure": "UNAVAILABLE"},
        caller_authority="WRONG",
    )
    assert ro_unauth.state == GateState.MISSING and ro_unauth.must_id == "PD-F9-001"

    ro_ws_win = evaluate_f9_metric({"must_id": "PD-CH5-012", "denominator": 5, "observation_window": "   "}, caller_authority=auth)
    assert ro_ws_win.state == GateState.MISSING and ro_ws_win.must_id == "PD-CH5-012"
    ro_bool_win = evaluate_f9_metric({"must_id": "PD-CH5-012", "denominator": 5, "observation_window": "true"}, caller_authority=auth)
    assert ro_bool_win.state == GateState.MISSING and ro_bool_win.must_id == "PD-CH5-012"

    ro_forged = evaluate_f9_metric(
        {"must_id": "PD-CH5-012", "denominator": 5, "observation_window": "1h", "unknown_telemetry_disclosure": "estimate"},
        caller_authority=auth,
    )
    assert ro_forged.state == GateState.MISSING and ro_forged.must_id == "PD-CH5-012"


