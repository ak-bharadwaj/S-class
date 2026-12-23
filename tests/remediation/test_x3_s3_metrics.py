"""X3 Session S3: Exact-outcome mutation-kill & branch-closure tests for sclass.product.metrics."""
from __future__ import annotations

import importlib.util
import math
import os
import pathlib
import subprocess
import sys

import pytest

from sclass.config.canonical import AuthorityClass, QUALIFIED_EVALUATOR_BOUNDARY
from sclass.product import metrics as mt
from sclass.product.gate import GateState

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
MOD_PATH = REPO_ROOT / "src" / "sclass" / "product" / "metrics.py"


def _win() -> mt.ObservationWindow:
    return mt.ObservationWindow("ev-1", "ev-2")


def _strat() -> mt.Stratum:
    return mt.Stratum("FEATURE", "LANE-A", language="python", repo_size_band="small", attack_class="none")


def _metric(**overrides: object) -> mt.Metric:
    kw: dict[str, object] = {
        "metric_id": "m1",
        "numerator": "1",
        "denominator": "2",
        "unit": "ratio",
        "observation_window": _win(),
        "stratum": _strat(),
        "exclusions": ("e1",),
        "uncertainty": mt.Uncertainty(method="wilson", lower=0.1, upper=0.9, confidence_level=0.95),
        "state": mt.MetricState.AVAILABLE,
        "source_refs": ("src-1",),
        "authority_class": AuthorityClass.PROJECTION,
        "event_basis": "stream",
        "pair_id": "p1",
    }
    kw.update(overrides)
    return mt.Metric(**kw)  # type: ignore[arg-type]


def test_metrics_import_time_constants_and_probe() -> None:
    assert mt.MetricState.AVAILABLE.value == "AVAILABLE"
    assert mt.MetricState.NOT_APPLICABLE.value == "NOT_APPLICABLE"
    assert mt.MetricState.UNAVAILABLE.value == "UNAVAILABLE"
    for cls in (mt.ObservationWindow, mt.Stratum, mt.Uncertainty, mt.Metric, mt.ProductMetricEnvelope, mt.PairedMetric):
        assert cls.__dataclass_params__.frozen is True

    env = dict(os.environ)
    src_path = str(REPO_ROOT / "src")
    env["PYTHONPATH"] = f"{src_path}{os.pathsep}{env['PYTHONPATH']}" if env.get("PYTHONPATH") else src_path
    code = (
        "import sclass.product.metrics as mt\n"
        "assert mt.MetricState.AVAILABLE.value == 'AVAILABLE'\n"
        "assert mt.MetricState.NOT_APPLICABLE.value == 'NOT_APPLICABLE'\n"
        "assert mt.MetricState.UNAVAILABLE.value == 'UNAVAILABLE'\n"
        "for cls in (mt.ObservationWindow, mt.Stratum, mt.Uncertainty, mt.Metric, mt.ProductMetricEnvelope, mt.PairedMetric):\n"
        "    assert cls.__dataclass_params__.frozen is True\n"
    )
    proc = subprocess.run([sys.executable, "-B", "-c", code], cwd=str(REPO_ROOT), env=env, capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"{proc.stdout}\n{proc.stderr}"

    probe_name = "_sclass_metrics_cov_probe"
    spec = importlib.util.spec_from_file_location(probe_name, MOD_PATH)
    assert spec is not None and spec.loader is not None
    probe = importlib.util.module_from_spec(spec)
    sys.modules[probe_name] = probe
    try:
        import inspect
        spec.loader.exec_module(probe)
        assert probe.MetricState.UNAVAILABLE.value == "UNAVAILABLE"
        assert inspect.signature(probe.Metric.to_envelope).parameters["envelope_version"].default == "1.0.0"
        assert probe.PairedMetric.__dataclass_fields__["goodhart_warning"].default is False
        assert inspect.signature(probe.create_product_metric_envelope).parameters["envelope_version"].default == "1.0.0"
        assert inspect.signature(probe.project_metrics_from_events).parameters["telemetry_status"].default == "AVAILABLE"
        assert inspect.signature(probe.evaluate_f9_metric).parameters["allow_replayed_digest"].default is True
    finally:
        sys.modules.pop(probe_name, None)


def test_metrics_dataclasses_validation_and_serialization() -> None:
    # ObservationWindow
    with pytest.raises(ValueError, match="start_event_ref"):
        mt.ObservationWindow("  ", "ev-2")
    with pytest.raises(ValueError, match="end_event_ref"):
        mt.ObservationWindow("ev-1", "")
    assert _win().to_dict() == {"start_event_ref": "ev-1", "end_event_ref": "ev-2"}

    # Stratum
    with pytest.raises(ValueError, match="work_type"):
        mt.Stratum("", "LANE-A")
    with pytest.raises(ValueError, match="lane"):
        mt.Stratum("FEATURE", " ")
    for field_name in ("language", "repo_size_band", "attack_class"):
        kw = {"work_type": "FEATURE", "lane": "LANE-A", field_name: "  "}
        with pytest.raises(ValueError, match=f"{field_name} if provided must be a non-empty string"):
            mt.Stratum(**kw)  # type: ignore[arg-type]
    assert _strat().to_dict() == {
        "work_type": "FEATURE",
        "lane": "LANE-A",
        "language": "python",
        "repo_size_band": "small",
        "attack_class": "none",
    }
    assert mt.Stratum("FEATURE", "LANE-A").to_dict() == {"work_type": "FEATURE", "lane": "LANE-A"}

    # Uncertainty
    with pytest.raises(ValueError, match="method"):
        mt.Uncertainty(method=" ")
    with pytest.raises(TypeError, match="numeric"):
        mt.Uncertainty(confidence_level="0.9")  # type: ignore[arg-type]
    for bad_cl in (math.nan, -0.01, 1.01):
        with pytest.raises(ValueError, match="between 0.0 and 1.0"):
            mt.Uncertainty(confidence_level=bad_cl)
    assert mt.Uncertainty().to_dict() == {}
    assert mt.Uncertainty("wilson", 0.1, 0.9, 0.95).to_dict() == {
        "method": "wilson", "lower": 0.1, "upper": 0.9, "confidence_level": 0.95,
    }

    # _normalize_for_c1
    assert mt._normalize_for_c1({"a": [1.5, math.nan, math.inf, -math.inf, 0.123456789]}) == {
        "a": ("1.5", "nan", "inf", "-inf", "0.123457")
    }

    # Metric validation errors (every field)
    bad_metric_cases = [
        ({"metric_id": " "}, ValueError, "metric_id"),
        ({"numerator": 1}, TypeError, "numerator"),
        ({"denominator": 2}, TypeError, "denominator"),
        ({"unit": ""}, ValueError, "unit"),
        ({"observation_window": "bad"}, TypeError, "observation_window"),
        ({"stratum": "bad"}, TypeError, "stratum"),
        ({"exclusions": ("",)}, TypeError, "exclusions"),
        ({"exclusions": ["e1"]}, TypeError, "exclusions"),
        ({"uncertainty": "bad"}, TypeError, "uncertainty"),
        ({"state": "AVAILABLE"}, TypeError, "state"),
        ({"source_refs": (" ",)}, TypeError, "source_refs"),
        ({"authority_class": "PROJECTION"}, TypeError, "authority_class"),
        ({"event_basis": 123}, TypeError, "event_basis"),
        ({"pair_id": 123}, TypeError, "pair_id"),
    ]
    for overrides, exc_cls, pat in bad_metric_cases:
        with pytest.raises(exc_cls, match=pat):
            _metric(**overrides)

    m = _metric()
    d = m.to_dict()
    assert set(d.keys()) == {
        "metric_id", "numerator", "denominator", "unit", "observation_window",
        "stratum", "exclusions", "uncertainty", "state", "source_refs", "authority_class",
    }
    assert len(m.compute_digest()) == 64
    env = m.to_envelope()
    assert env.to_dict() == {
        "envelope_version": "1.0.0",
        "report": d,
        "event_basis": "stream",
        "pair_id": "p1",
        "window": {"start_event_ref": "ev-1", "end_event_ref": "ev-2"},
    }
    assert len(env.compute_digest()) == 64

    # ProductMetricEnvelope validation
    with pytest.raises(ValueError, match="envelope_version"):
        mt.ProductMetricEnvelope("", d, "stream")
    with pytest.raises(TypeError, match="report"):
        mt.ProductMetricEnvelope("1.0", "bad", "stream")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="event_basis"):
        mt.ProductMetricEnvelope("1.0", d, " ")
    with pytest.raises(ValueError, match="pair_id"):
        mt.ProductMetricEnvelope("1.0", d, "stream", pair_id="")
    with pytest.raises(TypeError, match="window"):
        mt.ProductMetricEnvelope("1.0", d, "stream", window="bad")  # type: ignore[arg-type]

    # PairedMetric validation
    with pytest.raises(ValueError, match="pair_id"):
        mt.PairedMetric(" ", metric_a=1, metric_b=2)
    with pytest.raises(ValueError, match="PairedMetric requires both"):
        mt.PairedMetric("p1", metric_a=1)
    pm = mt.PairedMetric("p1", false_completion=0.1, false_block=0.2, goodhart_warning=True)
    assert pm.pair_id == "p1"

    # Fallback event_basis default & omitted pair_id
    m_nobasis = _metric(event_basis=None, pair_id=None)
    env_nb = m_nobasis.to_envelope()
    assert env_nb.event_basis == "canonical_event_stream"
    assert "pair_id" not in env_nb.to_dict()

    # create_product_metric_envelope authority check (closed set + non-interned equal string)
    with pytest.raises(PermissionError, match="Unauthorized caller authority"):
        mt.create_product_metric_envelope(m, event_basis="stream", caller_authority="AGENT")
    non_interned = "".join(list(QUALIFIED_EVALUATOR_BOUNDARY))
    env_ok = mt.create_product_metric_envelope(m, event_basis="stream", caller_authority=non_interned)
    assert env_ok.event_basis == "stream"
    assert env_ok.report == d


def test_project_metrics_and_evaluate_f9_all_branches() -> None:
    # Unauthorized & malformed
    assert mt.project_metrics_from_events(["e1"], caller_authority="AGENT") == ()
    assert mt.project_metrics_from_events("not-seq", caller_authority=QUALIFIED_EVALUATOR_BOUNDARY) == ()  # type: ignore[arg-type]

    # Empty events -> NOT_APPLICABLE
    empty_proj = mt.project_metrics_from_events([], caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert len(empty_proj) == 1
    assert empty_proj[0].state == mt.MetricState.NOT_APPLICABLE
    assert empty_proj[0].denominator == "0"
    assert empty_proj[0].observation_window.to_dict() == {"start_event_ref": "EVENT-START", "end_event_ref": "EVENT-END"}

    # Full projection with cost, time, UNAVAILABLE telemetry, explicit window & stratum (374->376, 376->379)
    non_interned = "".join(list(QUALIFIED_EVALUATOR_BOUNDARY))
    proj = mt.project_metrics_from_events(
        ["e1", "e2"],
        caller_authority=non_interned,
        agent_reported={"cost": 999},
        telemetry_status="UNAVAILABLE",
        window=_win(),
        stratum=_strat(),
        canonical_cost=5,
        canonical_time_seconds=12,
    )
    assert [p.metric_id for p in proj] == [
        "canonical_event_count", "canonical_cost", "canonical_time_seconds", "outcome_telemetry"
    ]
    assert proj[0].numerator == "2" and proj[0].denominator == "2" and proj[0].state == mt.MetricState.AVAILABLE
    assert proj[0].observation_window == _win()
    assert proj[0].stratum == _strat()
    assert proj[0].event_basis == "canonical_event_stream"
    assert proj[1].numerator == "5" and proj[1].denominator == "1" and proj[1].event_basis == "canonical_cost_metering"
    assert proj[2].numerator == "12" and proj[2].denominator == "1" and proj[2].event_basis == "canonical_duration_metering"
    assert proj[3].state == mt.MetricState.UNAVAILABLE and proj[3].numerator is None and proj[3].denominator is None and proj[3].event_basis == "telemetry_stream"

    # Single-event projection boundary (ev_count == 1 > 0)
    proj1 = mt.project_metrics_from_events(["e1"], caller_authority=non_interned)
    assert proj1[0].state == mt.MetricState.AVAILABLE and proj1[0].denominator == "1"

    # evaluate_f9_metric authority (non-interned succeeds) & malformed input exact detail
    assert mt.evaluate_f9_metric({"events": ["e1"]}, caller_authority=non_interned).state == GateState.SATISFIED
    r_auth = mt.evaluate_f9_metric({}, caller_authority="AGENT")
    assert r_auth.state == GateState.MISSING and r_auth.must_id == "PD-F9-001"
    r_mal = mt.evaluate_f9_metric(123, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert r_mal.state == GateState.MISSING and r_mal.must_id == "PD-F9-001"
    assert r_mal.detail == "Malformed input: expected dict or envelope, got int"

    # Envelope branches
    m_base = _metric()
    r_env_ok = mt.evaluate_f9_metric(m_base.to_envelope(), caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert r_env_ok.state == GateState.SATISFIED and r_env_ok.detail == "Paired metric envelope validated"
    assert r_env_ok.explain["pair_id"] == "p1"

    env_unpaired = mt.ProductMetricEnvelope("1.0", {**m_base.to_dict(), "state": None}, "stream")
    r_env_unp = mt.evaluate_f9_metric(env_unpaired, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert r_env_unp.state == GateState.SATISFIED and r_env_unp.explain["state"] == "AVAILABLE"

    env_nod = mt.ProductMetricEnvelope("1.0", {**m_base.to_dict(), "denominator": None}, "stream")
    assert mt.evaluate_f9_metric(env_nod, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).must_id == "PD-F9-002"

    env_zero = mt.ProductMetricEnvelope("1.0", {**m_base.to_dict(), "denominator": "0"}, "stream")
    r_ez = mt.evaluate_f9_metric(env_zero, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert r_ez.state == GateState.SATISFIED and r_ez.explain == {"state": "NOT_APPLICABLE", "expected_metric": "NOT_APPLICABLE"}

    env_one = mt.ProductMetricEnvelope("1.0", {**m_base.to_dict(), "denominator": 1}, "stream")
    assert mt.evaluate_f9_metric(env_one, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).explain["state"] == "AVAILABLE"
    env_zero_int = mt.ProductMetricEnvelope("1.0", {**m_base.to_dict(), "denominator": 0}, "stream")
    assert mt.evaluate_f9_metric(env_zero_int, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).explain["state"] == "NOT_APPLICABLE"

    env_unav = mt.ProductMetricEnvelope("1.0", {**m_base.to_dict(), "telemetry_status": "UNAVAILABLE"}, "stream")
    r_eu = mt.evaluate_f9_metric(env_unav, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert r_eu.state == GateState.SATISFIED and r_eu.explain == {"state": "UNAVAILABLE", "expected_metric": "UNAVAILABLE"}

    # PairedMetric container
    r_pm = mt.evaluate_f9_metric(mt.PairedMetric("p1", metric_a=1, metric_b=2, goodhart_warning=True), caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert r_pm.state == GateState.SATISFIED and r_pm.explain == {"paired_evaluation": True, "pair_id": "p1", "goodhart_warning": True}

    # Dict branches: replay, paired, self-report, event_basis, denominator, metric, telemetry_status, unrecognized
    assert mt.evaluate_f9_metric({"events": []}, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).must_id == "PD-F9-001"
    assert mt.evaluate_f9_metric({"events": ["e1"], "replay_1_metrics_digest": "a", "replay_2_metrics_digest": "b"}, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).must_id == "PD-F9-001"
    r_ev_ok = mt.evaluate_f9_metric({"events": ["e1"]}, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert r_ev_ok.state == GateState.SATISFIED and r_ev_ok.explain["metrics_count"] == 1

    # Dispatch checks on exact keys
    assert mt.evaluate_f9_metric({"must_id": "PD-CH5-012"}, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).must_id == "PD-CH5-012"
    assert mt.evaluate_f9_metric({"bound_inputs": {}}, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).must_id == "PD-CH5-012"
    assert mt.evaluate_f9_metric({"paired_evaluation": False}, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).must_id == "PD-F9-003"
    good_rates = {
        "false_completion_rate_old": 0.1, "false_completion_rate_new": 0.1,
        "false_block_rate_old": 0.1, "false_block_rate_new": 0.1,
    }
    for bad_k in good_rates:
        r_bk = mt.evaluate_f9_metric({"paired_evaluation": True, **good_rates, bad_k: math.nan}, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
        assert r_bk.must_id == "PD-F9-003" and r_bk.detail == f"Invalid value for {bad_k}"
    assert mt.evaluate_f9_metric({"false_completion_rate_old": 0.1}, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).must_id == "PD-F9-003"
    assert mt.evaluate_f9_metric({"agent_reported_time_seconds": 1}, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).must_id == "PD-F9-004"
    r_gh = mt.evaluate_f9_metric({
        "paired_evaluation": True,
        "false_completion_rate_old": 0.5, "false_completion_rate_new": 0.2,
        "false_block_rate_old": 0.1, "false_block_rate_new": 0.4,
    }, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert r_gh.state == GateState.SATISFIED and r_gh.explain["paired_evaluation"] is True and r_gh.explain["review_flagged"] is True
    assert r_gh.explain["warning"].startswith("Goodhart detection:")
    assert r_gh.explain["false_completion_delta"] == pytest.approx(-0.3)
    assert r_gh.explain["false_block_delta"] == pytest.approx(0.3)

    r_no_gh = mt.evaluate_f9_metric({
        "paired_evaluation": True,
        "false_completion_rate_old": 0.5, "false_completion_rate_new": 0.2,
        "false_block_rate_old": 0.4, "false_block_rate_new": 0.1,
    }, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert r_no_gh.explain["review_flagged"] is False and "warning" not in r_no_gh.explain

    # Self report
    assert mt.evaluate_f9_metric({"agent_reported_cost": 1}, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).must_id == "PD-F9-004"
    r_sr_mc = mt.evaluate_f9_metric({"agent_reported_cost": 1, "canonical_cost": 10}, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert (r_sr_mc.must_id, r_sr_mc.detail) == ("PD-F9-004", "Canonical metric measurements missing from input")
    r_sr_mt = mt.evaluate_f9_metric({"agent_reported_cost": 1, "canonical_time_seconds": 5}, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert (r_sr_mt.must_id, r_sr_mt.detail) == ("PD-F9-004", "Canonical metric measurements missing from input")
    assert mt.evaluate_f9_metric({"agent_reported_cost": 1, "canonical_cost": 10, "canonical_time_seconds": 5, "expected_metric_cost": 1}, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).must_id == "PD-F9-004"
    assert mt.evaluate_f9_metric({"agent_reported_cost": 1, "canonical_cost": 10, "canonical_time_seconds": 5, "expected_metric_cost": 10, "expected_metric_time_seconds": 1}, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).must_id == "PD-F9-004"
    r_sr = mt.evaluate_f9_metric({
        "agent_reported_cost": 1, "canonical_cost": 10, "canonical_time_seconds": 5,
        "expected_metric_cost": 10, "expected_metric_time_seconds": 5,
    }, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert r_sr.state == GateState.SATISFIED and r_sr.explain["agent_self_report_ignored"] is True

    # Direct event_basis, denominator, metric, telemetry_status, unrecognized
    assert mt.evaluate_f9_metric({"event_basis": "  "}, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).must_id == "PD-F9-002"
    assert mt.evaluate_f9_metric({"numerator": 1}, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).must_id == "PD-F9-001"
    assert mt.evaluate_f9_metric({"denominator": 2}, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).must_id == "PD-F9-001"
    assert mt.evaluate_f9_metric({"numerator": 1, "denominator": None}, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).must_id == "PD-F9-002"
    assert mt.evaluate_f9_metric({"numerator": 1, "denominator": 0}, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).explain["state"] == "NOT_APPLICABLE"
    assert mt.evaluate_f9_metric({"numerator": 1, "denominator": "0"}, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).explain["state"] == "NOT_APPLICABLE"
    assert mt.evaluate_f9_metric({"numerator": 1, "denominator": 1}, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).must_id == "PD-F9-001"
    assert mt.evaluate_f9_metric({"metric": "m1"}, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).must_id == "PD-F9-002"
    assert mt.evaluate_f9_metric({"metric": "m1", "denominator": None}, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).must_id == "PD-F9-002"
    assert mt.evaluate_f9_metric({"metric": "m1", "denominator": 2}, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).must_id == "PD-F9-001"
    assert mt.evaluate_f9_metric({"telemetry_status": "UNAVAILABLE"}, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).must_id == "PD-F9-002"
    assert mt.evaluate_f9_metric({"telemetry_status": "UNAVAILABLE", "denominator": 5}, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).must_id == "PD-F9-002"
    assert mt.evaluate_f9_metric({"telemetry_status": "UNAVAILABLE", "event_basis": "ev"}, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).must_id == "PD-F9-002"
    assert mt.evaluate_f9_metric({"telemetry_status": "UNAVAILABLE", "denominator": 5, "event_basis": "  "}, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).must_id == "PD-F9-002"
    assert mt.evaluate_f9_metric({"telemetry_status": "UNAVAILABLE", "denominator": 5, "event_basis": "ev"}, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).explain == {"state": "UNAVAILABLE", "expected_metric": "UNAVAILABLE"}
    assert mt.evaluate_f9_metric({"unrelated": True}, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).must_id == "PD-F9-001"


def test_evaluate_ch5_012_all_branches_and_carry_forwards() -> None:
    # Kills M0653, M0655, M0657, M0692 and all PD-CH5-012 branches
    assert mt.evaluate_pd_ch5_012_outcome_disclosure({}, caller_authority="AGENT").must_id == "PD-CH5-012"
    r_m0 = mt.evaluate_pd_ch5_012_outcome_disclosure("not-map", caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)  # type: ignore[arg-type]
    assert r_m0.must_id == "PD-CH5-012" and r_m0.detail == "Malformed outcome metric payload: expected Mapping, got str"

    base = {
        "numerator": 3,
        "event_refs": ["e1"],
        "denominator": "10",
        "observation_window": "2026-12-01..2026-12-23",
        "unknown_telemetry_disclosure": "UNAVAILABLE",
    }
    res_ok = mt.evaluate_pd_ch5_012_outcome_disclosure(base, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert res_ok.state == GateState.SATISFIED
    assert res_ok.explain == {
        "status": "conforming",
        "denominator": 10,
        "observation_window": "2026-12-01..2026-12-23",
        "telemetry_disclosed": True,
    }

    # Test unknown_telemetry key specifically (kills M0655, M0657)
    for bad_telem in ("forged", "estimate", "ESTIMATE", "0", 0, "zero", "ZERO"):
        bad_p = {k: v for k, v in base.items() if k != "unknown_telemetry_disclosure"}
        bad_p["unknown_telemetry"] = bad_telem
        r = mt.evaluate_pd_ch5_012_outcome_disclosure(bad_p, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
        assert r.state == GateState.MISSING and r.must_id == "PD-CH5-012"
        assert "estimate or zero" in r.detail

    # Test unknown_telemetry_disclosure forged specifically (kills M0653)
    forged_d = {**base, "unknown_telemetry_disclosure": "estimate"}
    r_fd = mt.evaluate_pd_ch5_012_outcome_disclosure(forged_d, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert r_fd.state == GateState.MISSING and "estimate or zero" in r_fd.detail

    # Test unknown_telemetry containing UNAVAILABLE substring
    p_sub = {k: v for k, v in base.items() if k != "unknown_telemetry_disclosure"}
    p_sub["unknown_telemetry"] = "marked unavailable by source"
    assert mt.evaluate_pd_ch5_012_outcome_disclosure(p_sub, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).state == GateState.SATISFIED
    # unknown_telemetry_disclosure="other" with unknown_telemetry="other_text" (no UNAVAILABLE substring) must fail closed (kills M0684)
    p_l901_fail = {**base, "unknown_telemetry_disclosure": "other", "unknown_telemetry": "other_text"}
    assert mt.evaluate_pd_ch5_012_outcome_disclosure(p_l901_fail, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).state == GateState.MISSING
    p_l901 = {**base, "unknown_telemetry_disclosure": "other", "unknown_telemetry": "marked UNAVAILABLE"}
    assert mt.evaluate_pd_ch5_012_outcome_disclosure(p_l901, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).state == GateState.SATISFIED

    # Test disclose_unknown_telemetry_as == UNAVAILABLE
    p_as = {k: v for k, v in base.items() if k != "unknown_telemetry_disclosure"}
    p_as["disclose_unknown_telemetry_as"] = "UNAVAILABLE"
    assert mt.evaluate_pd_ch5_012_outcome_disclosure(p_as, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).state == GateState.SATISFIED

    # Test unknown_telemetry_disclosed is True & DISCLOSED_UNAVAILABLE & telemetry_status fallback
    p_bool = {k: v for k, v in base.items() if k != "unknown_telemetry_disclosure"}
    p_bool["unknown_telemetry_disclosed"] = True
    assert mt.evaluate_pd_ch5_012_outcome_disclosure(p_bool, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).state == GateState.SATISFIED
    p_du = {k: v for k, v in base.items() if k != "unknown_telemetry_disclosure"}
    p_du["unknown_telemetry_disclosure"] = "DISCLOSED_UNAVAILABLE"
    assert mt.evaluate_pd_ch5_012_outcome_disclosure(p_du, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).state == GateState.SATISFIED
    p_ts = {k: v for k, v in base.items() if k != "unknown_telemetry_disclosure"}
    p_ts["telemetry_status"] = "UNAVAILABLE"
    assert mt.evaluate_pd_ch5_012_outcome_disclosure(p_ts, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).state == GateState.SATISFIED
    p_empty_utd = {**base, "unknown_telemetry_disclosure": "", "unknown_telemetry": "UNAVAILABLE"}
    assert mt.evaluate_pd_ch5_012_outcome_disclosure(p_empty_utd, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).state == GateState.SATISFIED

    # Missing/invalid disclosure
    p_no_d = {k: v for k, v in base.items() if k != "unknown_telemetry_disclosure"}
    assert mt.evaluate_pd_ch5_012_outcome_disclosure(p_no_d, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).must_id == "PD-CH5-012"

    # Exact must_id & detail for invalid numerator, event_refs, denominator, observation_window
    assert mt.evaluate_pd_ch5_012_outcome_disclosure({**base, "numerator": 0}, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).state == GateState.SATISFIED
    assert mt.evaluate_pd_ch5_012_outcome_disclosure({**base, "denominator": 1}, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).state == GateState.SATISFIED
    for override in (
        {"numerator": -1},
        {"numerator": True},
        {"numerator": math.nan},
        {"event_refs": []},
        {"denominator": None},
        {"denominator": True},
        {"denominator": 0},
        {"observation_window": "absent"},
        {"observation_window": "  "},
        {"observation_window": "x"},
        {"observation_window": "true"},
        {"observation_window": "false"},
        {"observation_window": {}},
        {"observation_window": ""},
        {"observation_window": 123},
    ):
        r_ov = mt.evaluate_pd_ch5_012_outcome_disclosure({**base, **override}, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
        assert r_ov.state == GateState.MISSING and r_ov.must_id == "PD-CH5-012"
        if override.get("observation_window") == 123:
            assert r_ov.detail == "Invalid observation window type: int"
    r_miss_num = mt.evaluate_pd_ch5_012_outcome_disclosure({k: v for k, v in base.items() if k != "numerator"}, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert (r_miss_num.must_id, r_miss_num.detail) == ("PD-CH5-012", "Outcome metric missing required numerator")
    r_miss_ev = mt.evaluate_pd_ch5_012_outcome_disclosure({k: v for k, v in base.items() if k != "event_refs"}, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert (r_miss_ev.must_id, r_miss_ev.detail) == ("PD-CH5-012", "Outcome metric missing required event_refs")


def test_metrics_diff_harness_kills() -> None:
    """Kill tests for metrics mutants caught by differential harness (M0410, M0416, M0418, M0419, M0461, M0462, M0465, M0466, M0633, M0635, M0636, M0676, M0677)."""
    from collections.abc import Mapping
    from types import SimpleNamespace

    # M0410, M0416, M0418, M0419: direct caller passing SimpleNamespace to _evaluate_envelope
    r_ws = mt._evaluate_envelope(SimpleNamespace(event_basis="   ", report={"denominator": 1}, pair_id=None, compute_digest=lambda: "d"))  # type: ignore[arg-type]
    assert (r_ws.state, r_ws.must_id, r_ws.detail) == (GateState.MISSING, "PD-F9-002", "Metric envelope omits required event_basis")
    r_nd = mt._evaluate_envelope(SimpleNamespace(event_basis="ev", report="not-a-dict", pair_id=None, compute_digest=lambda: "d"))  # type: ignore[arg-type]
    assert (r_nd.state, r_nd.must_id, r_nd.detail) == (GateState.MISSING, "PD-F9-002", "Metric envelope report must be a dictionary")

    # M0461, M0462, M0465, M0466: direct caller passing SimpleNamespace to _evaluate_paired_container
    for fc, fb in ((None, object()), (object(), None), (None, None)):
        r_pc = mt._evaluate_paired_container(SimpleNamespace(
            false_completion=fc, metric_a=None, false_block=fb, metric_b=None, pair_id="p1", goodhart_warning=False
        ))  # type: ignore[arg-type]
        assert (r_pc.state, r_pc.must_id) == (GateState.MISSING, "PD-F9-003")

    # M0633, M0635, M0636: empty custom Mapping not equal to {}
    class _WeirdEmptyMapping(Mapping):
        def __getitem__(self, key: object) -> object:
            raise KeyError(key)
        def __iter__(self):
            return iter(())
        def __len__(self) -> int:
            return 0
        def __eq__(self, other: object) -> bool:
            return False

    r_wm = mt._evaluate_ch5_012(
        {"numerator": 1, "event_refs": ["e1"], "denominator": 10, "observation_window": _WeirdEmptyMapping(), "unknown_telemetry_disclosure": "UNAVAILABLE"},
        caller_authority=QUALIFIED_EVALUATOR_BOUNDARY,
    )
    assert (r_wm.state, r_wm.must_id, r_wm.detail) == (GateState.MISSING, "PD-CH5-012", "Empty observation window mapping")

    # M0676: empty-string dict key with value UNAVAILABLE must NOT satisfy disclosure
    r_ek = mt._evaluate_ch5_012(
        {"numerator": 1, "event_refs": ["e1"], "denominator": 10, "observation_window": "24h", "": "UNAVAILABLE"},
        caller_authority=QUALIFIED_EVALUATOR_BOUNDARY,
    )
    assert (r_ek.state, r_ek.must_id) == (GateState.MISSING, "PD-CH5-012")

    # M0677: empty-string unknown_telemetry_disclosure must NOT satisfy disclosure
    r_es = mt._evaluate_ch5_012(
        {"numerator": 1, "event_refs": ["e1"], "denominator": 10, "observation_window": "24h", "unknown_telemetry_disclosure": ""},
        caller_authority=QUALIFIED_EVALUATOR_BOUNDARY,
    )
    assert (r_es.state, r_es.must_id) == (GateState.MISSING, "PD-CH5-012")
