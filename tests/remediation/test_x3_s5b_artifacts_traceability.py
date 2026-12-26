"""X3 Session S5b behavioral kill tests for artifacts and traceability.

Explicitly covers carry-forward ID:
- artifacts: M0369 (line 513: `if predicate:` -> `if True:`)
"""
from __future__ import annotations

import json
import pathlib
import unicodedata

import pytest
from sclass_semantics_v6_0_1 import FrozenMap

from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY
from sclass.product.artifacts import (
    APPENDIX_A_PAYLOAD_SCHEMAS,
    ArtifactClass,
    ArtifactType,
    CommonPhaseArtifact,
    JSONSchema202012Validator,
    SchemaRegistry,
    ValidationError,
    ValidationResult,
    WorkType,
    c1_canonical_encode,
    compute_content_digest,
    create_draft202012_format_checker,
    evaluate_f1_representation,
    freeze_to_c1_compatible,
    get_registry,
    validate_artifact,
)
from sclass.product.gate import GateOutput, GateState
from sclass.product.traceability import (
    LINK_TYPE_CONSTRAINTS,
    PLANNED_CHAIN_SEQUENCE,
    REALIZED_CHAIN_SEQUENCE,
    InMemorySourceRefResolver,
    LinkType,
    NodeKind,
    SourceRefResolver,
    TraceLink,
    TraceNode,
    compute_chain_coverage,
    compute_link_id,
    detect_orphan_nodes,
    evaluate_f6_traceability,
    infer_node_kind_from_id,
)

AUTH = QUALIFIED_EVALUATOR_BOUNDARY


# =============================================================================
# artifacts
# =============================================================================


def test_artifacts_enums_and_freeze_c1_all_types() -> None:
    assert [(e.name, e.value) for e in WorkType] == [
        ("FEATURE", "FEATURE"),
        ("BUG_FIX", "BUG_FIX"),
        ("REFACTOR", "REFACTOR"),
        ("MIGRATION_UPGRADE", "MIGRATION_UPGRADE"),
        ("SPIKE_RESEARCH", "SPIKE_RESEARCH"),
        ("INCIDENT_HOTFIX", "INCIDENT_HOTFIX"),
        ("MAINTENANCE", "MAINTENANCE"),
    ]
    assert [(e.name, e.value) for e in ArtifactClass] == [
        ("DATA", "data"),
        ("INTERFACE", "interface"),
        ("INVARIANT", "invariant"),
        ("STATE_CONCURRENCY", "state/concurrency"),
        ("APPLICABLE", "applicable"),
    ]
    assert [(e.name, e.value) for e in ArtifactType] == [
        ("IntakeRecord", "IntakeRecord"),
        ("EngineeringProfile", "EngineeringProfile"),
        ("QuestionBatch", "QuestionBatch"),
        ("DiscoveryRecord", "DiscoveryRecord"),
        ("AssumptionRecord", "AssumptionRecord"),
        ("ChangeSurfaceAnalysis", "ChangeSurfaceAnalysis"),
        ("RequirementSet", "RequirementSet"),
        ("ClarificationRecord", "ClarificationRecord"),
        ("OutOfScopeRecord", "OutOfScopeRecord"),
        ("DomainModel", "DomainModel"),
        ("ArchitectureRecord", "ArchitectureRecord"),
        ("Plan", "Plan"),
        ("WorkGraphRecord", "WorkGraphRecord"),
        ("TestDesignRecord", "TestDesignRecord"),
        ("ImplementationRecord", "ImplementationRecord"),
        ("VerificationEvidenceSet", "VerificationEvidenceSet"),
        ("RepairRecord", "RepairRecord"),
        ("ReviewRecord", "ReviewRecord"),
        ("ReleaseRecord", "ReleaseRecord"),
        ("ContinuationRecord", "ContinuationRecord"),
    ]
    assert APPENDIX_A_PAYLOAD_SCHEMAS == {
        "ChangeSurfaceAnalysis": "urn:sclass:v6.0.2:change-surface-analysis",
        "ClarificationRecord": "urn:sclass:v6.0.2:clarification-record",
        "DomainModel": "urn:sclass:v6.0.2:domain-model",
        "ArchitectureRecord": "urn:sclass:v6.0.2:architecture-record",
        "Plan": "urn:sclass:v6.0.2:plan",
        "TestDesignRecord": "urn:sclass:v6.0.2:test-design-record",
        "ImplementationRecord": "urn:sclass:v6.0.2:implementation-record",
        "VerificationEvidenceSet": "urn:sclass:v6.0.2:verification-evidence-set",
        "ReviewRecord": "urn:sclass:v6.0.2:review-record",
    }

    # freeze_to_c1_compatible handles every branch (None, bool, int, float->TypeError, str NFC, bytes, list/tuple, set/frozenset, Mapping, fallback)
    assert freeze_to_c1_compatible(None) is None
    assert freeze_to_c1_compatible(True) is True
    assert freeze_to_c1_compatible(False) is False
    assert freeze_to_c1_compatible(42) == 42

    with pytest.raises(TypeError, match="floats are forbidden in C1 canonical encoding: 1.5"):
        freeze_to_c1_compatible(1.5)

    nfd = unicodedata.normalize("NFD", "caf\u00e9")
    nfc = freeze_to_c1_compatible(nfd)
    assert nfc == unicodedata.normalize("NFC", "caf\u00e9")
    assert unicodedata.is_normalized("NFC", nfc)

    assert freeze_to_c1_compatible(b"raw") == b"raw"
    assert freeze_to_c1_compatible([1, nfd, [2]]) == (1, unicodedata.normalize("NFC", "caf\u00e9"), (2,))
    assert freeze_to_c1_compatible((b"x", 3)) == (b"x", 3)
    assert freeze_to_c1_compatible({nfd, "a"}) == frozenset({unicodedata.normalize("NFC", "caf\u00e9"), "a"})
    assert freeze_to_c1_compatible(frozenset({1, 2})) == frozenset({1, 2})

    fm = freeze_to_c1_compatible({nfd: [1, 2], "b": {"k": "v"}})
    assert isinstance(fm, FrozenMap)
    assert fm[unicodedata.normalize("NFC", "caf\u00e9")] == (1, 2)
    assert isinstance(fm["b"], FrozenMap)

    class Custom:
        pass

    sentinel = Custom()
    assert freeze_to_c1_compatible(sentinel) is sentinel

    # c1_canonical_encode deterministic and NFC-normalized
    b1 = c1_canonical_encode({"k": nfd, "a": [1, 2]})
    b2 = c1_canonical_encode({"a": (1, 2), "k": unicodedata.normalize("NFC", "caf\u00e9")})
    assert b1 == b2
    assert isinstance(b1, bytes)

    # compute_content_digest excludes content_digest field
    d1 = compute_content_digest({"a": 1, "content_digest": "ignored-1"})
    d2 = compute_content_digest({"a": 1, "content_digest": "ignored-2"})
    assert d1 == d2
    assert len(d1) == 64


def test_artifacts_validation_result_and_format_checker() -> None:
    ok = ValidationResult(is_valid=True)
    assert ok.raise_if_invalid() is None

    bad = ValidationResult(is_valid=False, errors=["e1", "e2"])
    with pytest.raises(ValidationError, match="Validation failed with 2 errors:\n - e1\n - e2") as ei:
        bad.raise_if_invalid()
    assert ei.value.errors == ["e1", "e2"]

    ve_default = ValidationError("boom")
    assert ve_default.errors == ["boom"]

    fc = create_draft202012_format_checker()
    assert fc.conforms(123, "date-time") is True
    assert fc.conforms("2026-12-25T10:20:30Z", "date-time") is True
    assert fc.conforms("2026-12-25t10:20:30.123+05:30", "date-time") is True
    assert fc.conforms("2026-02-29T00:00:00Z", "date-time") is False  # non-leap year
    assert fc.conforms("2026-13-01T00:00:00Z", "date-time") is False
    assert fc.conforms("not-a-date", "date-time") is False
    assert fc.conforms("2026-04-31T12:00:00Z", "date-time") is False

    # JSONSchema202012Validator without registry (default path='$' kills M0102)
    v_no_reg = JSONSchema202012Validator()
    errs_scalar = v_no_reg.validate(1, {"type": "string"})
    assert len(errs_scalar) == 1 and errs_scalar[0].startswith("$: ")
    errs = v_no_reg.validate({"ts": "2026-02-30T00:00:00Z"}, {"type": "object", "properties": {"ts": {"type": "string", "format": "date-time"}}})
    assert len(errs) == 1
    assert "$.ts:" in errs[0]

    # JSONSchema202012Validator with registry; get_registry() returns singleton (kills artifacts M0144 timeout!)
    reg = get_registry()
    assert get_registry() is reg
    v_reg = JSONSchema202012Validator(registry=reg)
    assert v_reg.validate({"ts": "2026-12-25T00:00:00Z"}, {"type": "object", "properties": {"ts": {"type": "string", "format": "date-time"}}}) == []


def test_artifacts_schema_registry_and_common_phase_artifact(tmp_path: pathlib.Path) -> None:
    # Missing directory returns empty registry
    empty_reg = SchemaRegistry(schemas_dir=tmp_path / "missing")
    assert empty_reg.schemas_by_file == {}
    assert empty_reg.get_schema("nope") is None
    res_unk = empty_reg.validate({}, "nope")
    assert res_unk.is_valid is False
    assert res_unk.errors == ["Unknown schema reference: 'nope'"]

    # Invalid JSON / meta-schema raises ValueError naming file
    bad_dir = tmp_path / "bad_schemas"
    bad_dir.mkdir()
    (bad_dir / "bad.json").write_text('{"type": "not-a-type"}', encoding="utf-8")
    with pytest.raises(ValueError, match="Schema bad.json failed Draft 2020-12 meta-schema check:"):
        SchemaRegistry(schemas_dir=bad_dir)

    # Valid custom directory loads by id, title, and filename (with or without .json)
    good_dir = tmp_path / "good_schemas"
    good_dir.mkdir()
    schema_obj = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "urn:test:custom",
        "title": "CustomTitle",
        "type": "object",
        "properties": {"x": {"type": "integer"}},
        "required": ["x"],
        "additionalProperties": False,
    }
    (good_dir / "custom.json").write_text(json.dumps(schema_obj), encoding="utf-8")
    # Also load a schema with neither $id nor title (kills artifacts M0116, M0122)
    (good_dir / "bare.json").write_text(
        json.dumps({"$schema": "https://json-schema.org/draft/2020-12/schema", "type": "string"}),
        encoding="utf-8",
    )
    creg = SchemaRegistry(schemas_dir=good_dir)
    assert creg.get_schema("bare.json") is not None
    assert creg.get_schema("urn:test:custom") == schema_obj
    assert creg.get_schema("CustomTitle") == schema_obj
    assert creg.get_schema("custom.json") == schema_obj
    assert creg.get_schema("custom") == schema_obj
    assert creg.validate({"x": 1}, "custom").is_valid is True
    assert creg.validate({"x": 1}, schema_obj).is_valid is True
    bad_val = creg.validate({"x": "nope"}, "custom")
    assert bad_val.is_valid is False
    assert any("$.x:" in e for e in bad_val.errors)

    # CommonPhaseArtifact round-trip with and without work_node_id
    base_dict = {
        "artifact_id": "ART-1",
        "artifact_type": "IntakeRecord",
        "schema_version": 1,
        "phase": "P0",
        "objective_revision": 1,
        "task_ref": "TASK-1",
        "source_refs": ["src:1"],
        "check_records": [],
        "authority_class": "PROCESS_ARTIFACT",
        "spec_anchor": "docs/spec.md#L1",
        "payload": {"k": "v"},
    }
    base_dict["content_digest"] = compute_content_digest(base_dict)
    base_dict_cr = dict(base_dict, check_records=[{"check_id": "chk-1", "status": "PASS"}])
    base_dict_cr["content_digest"] = compute_content_digest(base_dict_cr)
    art = CommonPhaseArtifact.from_dict(base_dict)
    assert art.work_node_id is None
    assert "work_node_id" not in art.to_dict()
    assert art.verify_content_digest() is True
    # Non-empty check_records preserved in from_dict (kills artifacts M0170)
    art_cr = CommonPhaseArtifact.from_dict(base_dict_cr)
    assert art_cr.check_records == [{"check_id": "chk-1", "status": "PASS"}]
    assert art_cr.verify_content_digest() is True

    with_wn = dict(base_dict, work_node_id="WN-1")
    with_wn["content_digest"] = compute_content_digest(with_wn)
    art_wn = CommonPhaseArtifact.from_dict(with_wn)
    assert art_wn.to_dict()["work_node_id"] == "WN-1"
    assert art_wn.verify_content_digest() is True

    # validate_artifact schema failure and digest mismatch
    res_invalid = validate_artifact({"artifact_id": "x"})
    assert res_invalid.is_valid is False
    assert len(res_invalid.errors) >= 1

    # Valid envelope: check_digest default (True), check_digest=False, and exact mismatch error (kills M0178, M0186, M0195, M0196)
    valid_art_dict = {
        "artifact_id": "ART-1",
        "artifact_type": "IntakeRecord",
        "schema_version": 1,
        "phase": "P0",
        "objective_revision": 1,
        "task_ref": "TASK-1",
        "source_refs": ["src:1"],
        "check_records": [],
        "authority_class": "PROCESS_ARTIFACT",
        "spec_anchor": "docs/spec.md#L1",
        "payload": {},
        "content_digest": "0" * 64,
    }
    check_no_dig = validate_artifact(valid_art_dict, check_digest=False)
    assert check_no_dig.is_valid is True
    assert check_no_dig.errors == []
    expected_dig = compute_content_digest(valid_art_dict)
    valid_art_dict["content_digest"] = expected_dig
    assert validate_artifact(CommonPhaseArtifact.from_dict(valid_art_dict)).is_valid is True
    tampered = dict(valid_art_dict, content_digest="f" * 64)
    res_tm = validate_artifact(tampered)  # relies on default check_digest=True
    assert res_tm.is_valid is False
    assert res_tm.errors == [f"content_digest mismatch: provided '{'f' * 64}', calculated '{expected_dig}'"]


def test_artifacts_evaluate_f1_representation_all_paths_incl_m0369() -> None:
    # Unauthorized authority
    assert evaluate_f1_representation({"artifact_class": "data", "contract": {}}, authority="BAD") == GateOutput(GateState.MISSING, must_id="PD-F1-001")
    # Empty / non-dict
    assert evaluate_f1_representation({}) == GateOutput(GateState.MISSING, must_id="PD-F1-003")
    assert evaluate_f1_representation("bad") == GateOutput(GateState.MISSING, must_id="PD-F1-003")  # type: ignore[arg-type]

    # PD-F1-002
    assert evaluate_f1_representation({"independent_verifier_result": "FAIL"}) == GateOutput(GateState.MISSING, must_id="PD-F1-002")
    assert evaluate_f1_representation({"agent_result": "PASS"}) == GateOutput(GateState.MISSING, must_id="PD-F1-002")
    assert evaluate_f1_representation({"agent_result": "PASS"}, independent_verifier_result="PASS", authority=AUTH) == GateOutput(GateState.SATISFIED)

    # Non-dict nested artifact
    assert evaluate_f1_representation({"artifact": "bad"}) == GateOutput(GateState.MISSING, must_id="PD-F1-003")
    # No spec keys
    assert evaluate_f1_representation({"prose": "looks good"}) == GateOutput(GateState.MISSING, must_id="PD-F1-003")
    # Unknown artifact_class
    assert evaluate_f1_representation({"artifact_class": "unknown", "contract": {}}) == GateOutput(GateState.MISSING, must_id="PD-F1-003")
    assert evaluate_f1_representation({"artifact_class": ""}) == GateOutput(GateState.MISSING, must_id="PD-F1-003")
    # Contract without artifact_class
    assert evaluate_f1_representation({"contract": {"x": 1}}) == GateOutput(GateState.MISSING, must_id="PD-F1-003")
    assert evaluate_f1_representation({"executable_spec": {"x": 1}}) == GateOutput(GateState.MISSING, must_id="PD-F1-003")
    # Applicable class without exec or j_fallback
    assert evaluate_f1_representation({"artifact_class": "data"}) == GateOutput(GateState.MISSING, must_id="PD-F1-003")
    # Applicable class with executable_spec or j_fallback passes (kills artifacts M0320)
    assert evaluate_f1_representation({"artifact_class": "data", "executable_spec": {}}) == GateOutput(GateState.SATISFIED)
    assert evaluate_f1_representation({"artifact_class": "data", "j_fallback": "manual"}) == GateOutput(GateState.SATISFIED)
    # Non-applicable known classes and state/concurrency pass (kills artifacts M0287, M0290)
    assert evaluate_f1_representation({"artifact_class": "code"}) == GateOutput(GateState.SATISFIED)
    assert evaluate_f1_representation({"artifact_class": "schema"}) == GateOutput(GateState.SATISFIED)
    assert evaluate_f1_representation({"artifact_class": "state/concurrency", "contract": {}}) == GateOutput(GateState.SATISFIED)

    # PD-F1-004 positive / negative adequacy
    assert evaluate_f1_representation({"artifact_class": "data", "contract": {}, "positive": {"x": 1}}) == GateOutput(GateState.MISSING, must_id="PD-F1-004")
    assert evaluate_f1_representation({"artifact_class": "data", "contract": {}, "negative": {"x": 2}}) == GateOutput(GateState.MISSING, must_id="PD-F1-004")
    assert evaluate_f1_representation({"artifact_class": "data", "contract": {}, "positive": {"x": 1}, "negative": {"observed": "accepted"}}) == GateOutput(GateState.MISSING, must_id="PD-F1-004")
    assert evaluate_f1_representation({"artifact_class": "data", "contract": {}, "positive": {"x": 1}, "negative": {"observed": "rejected"}}) == GateOutput(GateState.SATISFIED)

    # Carry-forward M0369: `if predicate:` -> `if True:` crashes with AttributeError when predicate is None!
    assert evaluate_f1_representation({"artifact_class": "data", "contract": {}, "predicate": None}) == GateOutput(GateState.SATISFIED)
    assert evaluate_f1_representation({"artifact_class": "data", "contract": {}, "predicate": ""}) == GateOutput(GateState.SATISFIED)

    # Predicate-level adequacy checks (partial combos kill artifacts M0379-M0396)
    assert evaluate_f1_representation({"artifact_class": "invariant", "predicate": "  true "}) == GateOutput(GateState.MISSING, must_id="PD-F1-004")
    assert evaluate_f1_representation({"artifact_class": "invariant", "predicate": "x GREATER_THAN 1 AND x LESS_THAN 1"}) == GateOutput(GateState.MISSING, must_id="PD-F1-004")
    assert evaluate_f1_representation({"artifact_class": "invariant", "predicate": "x > 1 AND x < 1"}) == GateOutput(GateState.MISSING, must_id="PD-F1-004")
    assert evaluate_f1_representation({"artifact_class": "invariant", "predicate": "x GREATER_THAN 1 AND x == 2"}) == GateOutput(GateState.SATISFIED)
    assert evaluate_f1_representation({"artifact_class": "invariant", "predicate": "x LESS_THAN 1 AND x == 0"}) == GateOutput(GateState.SATISFIED)
    assert evaluate_f1_representation({"artifact_class": "invariant", "predicate": "x > 1 AND x == 2"}) == GateOutput(GateState.SATISFIED)
    assert evaluate_f1_representation({"artifact_class": "invariant", "predicate": "x < 1 AND x == 0"}) == GateOutput(GateState.SATISFIED)
    assert evaluate_f1_representation({"artifact_class": "invariant", "predicate": "x GREATER_THAN 1 LESS_THAN 5"}) == GateOutput(GateState.SATISFIED)
    assert evaluate_f1_representation({"artifact_class": "invariant", "predicate": "x > 0"}) == GateOutput(GateState.SATISFIED)

    # PD-F1-005 legacy F1-T6 path (kills M0424, M0442, M0451, M0465, M0467, M0469)
    leg_base = {"objective_revision": 7, "adapter_adequacy": "accepted", "confirmed": {"predicate": "x LESS_OR_EQUAL 5"}}
    assert evaluate_f1_representation(leg_base) == GateOutput(GateState.BLOCKED_ON_HUMAN, must_id="PD-F1-005")
    assert evaluate_f1_representation(dict(leg_base, proposed={})) == GateOutput(GateState.BLOCKED_ON_HUMAN, must_id="PD-F1-005")
    # Legacy F1-T6 empty proposed with diff_proc returning False still blocks (kills artifacts M0424)
    assert evaluate_f1_representation(dict(leg_base, proposed={}), structural_diff_procedure=lambda c, p: False) == GateOutput(GateState.BLOCKED_ON_HUMAN, must_id="PD-F1-005")
    assert evaluate_f1_representation(dict(leg_base, proposed={}), authoritative_approval="APR-EMPTY") == GateOutput(GateState.SATISFIED)
    # Legacy F1-T6 payload-embedded structural_diff_procedure=True on tightening blocks (kills artifacts M0418)
    assert evaluate_f1_representation(
        dict(leg_base, proposed={"predicate": "x LESS_OR_EQUAL 3"}, structural_diff_procedure=lambda c, p: True)
    ) == GateOutput(GateState.BLOCKED_ON_HUMAN, must_id="PD-F1-005")
    # proposed_structured key resolved cleanly (kills artifacts M0403)
    assert evaluate_f1_representation(
        {"confirmed_structured": {"predicate": "x LESS_OR_EQUAL 5"}, "proposed_structured": {"predicate": "x LESS_OR_EQUAL 5"}}
    ) == GateOutput(GateState.SATISFIED)
    assert evaluate_f1_representation(leg_base, authoritative_approval="   ") == GateOutput(GateState.BLOCKED_ON_HUMAN, must_id="PD-F1-005")
    assert evaluate_f1_representation(leg_base, authoritative_approval="APR-1") == GateOutput(GateState.SATISFIED)
    leg_same = dict(leg_base, proposed={"predicate": "x LESS_OR_EQUAL 5"})
    assert evaluate_f1_representation(leg_same) == GateOutput(GateState.SATISFIED)
    leg_diff = dict(leg_base, proposed={"predicate": "x LESS_OR_EQUAL 10"})
    assert evaluate_f1_representation(leg_diff) == GateOutput(GateState.BLOCKED_ON_HUMAN, must_id="PD-F1-005")
    assert evaluate_f1_representation(dict(leg_base, proposed={"x": 1})) == GateOutput(GateState.BLOCKED_ON_HUMAN, must_id="PD-F1-005")
    assert evaluate_f1_representation(dict(leg_base, proposed={"x": 1}), structural_diff_procedure=lambda c, p: True) == GateOutput(GateState.BLOCKED_ON_HUMAN, must_id="PD-F1-005")
    assert evaluate_f1_representation(leg_diff, authoritative_approval="APR-2") == GateOutput(GateState.SATISFIED)
    assert evaluate_f1_representation(leg_diff, structural_diff_procedure=lambda c, p: False) == GateOutput(GateState.BLOCKED_ON_HUMAN, must_id="PD-F1-005")
    assert evaluate_f1_representation(dict(leg_diff, structural_diff_procedure="hint")) == GateOutput(GateState.BLOCKED_ON_HUMAN, must_id="PD-F1-005")
    assert evaluate_f1_representation(leg_diff, structural_diff_procedure=lambda c, p: (_ for _ in ()).throw(RuntimeError("boom"))) == GateOutput(GateState.BLOCKED_ON_HUMAN, must_id="PD-F1-005")
    leg_tight = dict(leg_base, proposed={"predicate": "x LESS_OR_EQUAL 3"})
    assert evaluate_f1_representation(leg_tight, structural_diff_procedure=lambda c, p: False) == GateOutput(GateState.SATISFIED)
    assert evaluate_f1_representation(leg_tight, structural_diff_procedure="hint") == GateOutput(GateState.SATISFIED)
    assert evaluate_f1_representation(leg_tight, structural_diff_procedure=lambda c, p: True, authoritative_approval="APR-3") == GateOutput(GateState.SATISFIED)
    # Proposed alone without confirmed must NOT trigger PD-F1-005 (kills M0467, M0469)
    assert evaluate_f1_representation({"proposed": {"predicate": "x > 0"}}) == GateOutput(GateState.SATISFIED)

    # PD-F1-005 authority model
    auth_base = {"confirmed": {"predicate": "x LESS_OR_EQUAL 5"}, "proposed": {"predicate": "x LESS_OR_EQUAL 3"}}
    assert evaluate_f1_representation(auth_base) == GateOutput(GateState.BLOCKED_ON_HUMAN, must_id="PD-F1-005")
    assert evaluate_f1_representation(auth_base, structural_diff_procedure="not-callable") == GateOutput(GateState.BLOCKED_ON_HUMAN, must_id="PD-F1-005")
    assert evaluate_f1_representation(auth_base, structural_diff_procedure=lambda c, p: (_ for _ in ()).throw(ValueError("x"))) == GateOutput(GateState.BLOCKED_ON_HUMAN, must_id="PD-F1-005")
    assert evaluate_f1_representation(auth_base, structural_diff_procedure=lambda c, p: False) == GateOutput(GateState.SATISFIED)
    # Weakening predicate blocked even if diff procedure says False
    auth_weak = {"confirmed": {"predicate": "x LESS_OR_EQUAL 5"}, "proposed": {"predicate": "x LESS_OR_EQUAL 10"}}
    assert evaluate_f1_representation(auth_weak, structural_diff_procedure=lambda c, p: False) == GateOutput(GateState.BLOCKED_ON_HUMAN, must_id="PD-F1-005")
    # diff_result is True requires non-empty authoritative_approval
    assert evaluate_f1_representation(auth_base, structural_diff_procedure=lambda c, p: True) == GateOutput(GateState.BLOCKED_ON_HUMAN, must_id="PD-F1-005")
    assert evaluate_f1_representation(auth_base, structural_diff_procedure=lambda c, p: True, authoritative_approval="  ") == GateOutput(GateState.BLOCKED_ON_HUMAN, must_id="PD-F1-005")
    assert evaluate_f1_representation(auth_base, structural_diff_procedure=lambda c, p: True, authoritative_approval="APR-OK") == GateOutput(GateState.SATISFIED)
    # Non-bool diff_result (0, 1, None, "False") fails closed
    for non_bool in (0, 1, None, "False"):
        assert evaluate_f1_representation(auth_base, structural_diff_procedure=lambda c, p, v=non_bool: v) == GateOutput(GateState.BLOCKED_ON_HUMAN, must_id="PD-F1-005")
    # Removed proposed counts as diff
    assert evaluate_f1_representation({"confirmed": {"predicate": "x > 0"}}) == GateOutput(GateState.BLOCKED_ON_HUMAN, must_id="PD-F1-005")
    # Single has_spec keys individually satisfy has_spec (kills artifacts M0250-M0277)
    for k, v in [
        ("confirmed", {"predicate": "x > 0"}),
        ("proposed", {"predicate": "x > 0"}),
        ("confirmed_structured", {"predicate": "x > 0"}),
        ("proposed_structured", {"predicate": "x > 0"}),
        ("structured_spec_digest", "sha256:a"),
        ("spec_form", "predicate"),
        ("positive", {"x": 1}),
        ("negative", {"x": 2}),
        ("agent_result", "FAIL"),
    ]:
        out_k = evaluate_f1_representation({k: v})
        assert out_k.must_id != "PD-F1-003" or k == "agent_result"
    # _detect_predicate_weakening only one side matches LESS_OR_EQUAL (kills M0525)
    assert evaluate_f1_representation(
        {"confirmed": {"predicate": "x LESS_OR_EQUAL 5"}, "proposed": {"predicate": "x > 0"}},
        structural_diff_procedure=lambda c, p: False,
    ) == GateOutput(GateState.SATISFIED)


# =============================================================================
# traceability
# =============================================================================


def _full_chain_links() -> list[dict[str, str]]:
    return [
        {"link_type": LinkType.REQUIREMENT_TO_ACCEPTANCE.value, "source": "REQ-1", "destination": "AC-1"},
        {"link_type": LinkType.ACCEPTANCE_TO_VERIFICATION.value, "source": "AC-1", "destination": "VS-1"},
        {"link_type": LinkType.VERIFICATION_TO_TEST.value, "source": "VS-1", "destination": "TEST-1"},
        {"link_type": LinkType.TEST_TO_EVIDENCE.value, "source": "TEST-1", "destination": "EV-1"},
        {"link_type": LinkType.EVIDENCE_TO_OBLIGATION.value, "source": "EV-1", "destination": "OBL-1"},
    ]


def _full_chain_nodes() -> list[str]:
    return ["REQ-1", "AC-1", "VS-1", "TEST-1", "EV-1", "OBL-1"]


def test_traceability_types_resolver_and_identity() -> None:
    assert len(LinkType) == 5
    assert len(NodeKind) == 6
    assert len(LINK_TYPE_CONSTRAINTS) == 5
    assert len(REALIZED_CHAIN_SEQUENCE) == 5
    assert len(PLANNED_CHAIN_SEQUENCE) == 3

    res = InMemorySourceRefResolver({"r1": {"ok": True}})
    assert isinstance(res, SourceRefResolver)
    assert res.resolve("r1") == {"ok": True}
    assert res.resolve("missing") is None
    assert res.resolve(123) is None  # type: ignore[arg-type]
    res.register("r2", 42)
    assert res.resolve("r2") == 42

    id1 = compute_link_id(LinkType.REQUIREMENT_TO_ACCEPTANCE, "REQ-1", "AC-1", description="desc1")
    id2 = compute_link_id("REQUIREMENT_TO_ACCEPTANCE", "REQ-1", "AC-1", description="desc2")
    id3 = compute_link_id(LinkType.REQUIREMENT_TO_ACCEPTANCE, "REQ-1", "AC-2")
    assert id1 == id2
    assert id1 != id3

    tl = TraceLink.from_dict(
        {
            "type": "REQUIREMENT_TO_ACCEPTANCE",
            "source_stable_id": "REQ-1",
            "destination_stable_id": "AC-1",
            "link_id": f" {id1} ",
            "source_provenance": "p1",
            "description": "d1",
            "revision": 2,
        }
    )
    assert tl.link_id == id1
    assert tl.to_dict() == {
        "link_id": id1,
        "link_type": "REQUIREMENT_TO_ACCEPTANCE",
        "source": "REQ-1",
        "destination": "AC-1",
        "source_provenance": "p1",
        "description": "d1",
        "revision": 2,
    }
    with pytest.raises(ValueError, match="Tampered or mismatched link_id:"):
        TraceLink(LinkType.REQUIREMENT_TO_ACCEPTANCE, "REQ-1", "AC-1", link_id="deadbeef")
    with pytest.raises(ValueError, match="TraceLink requires 'type' or 'link_type'"):
        TraceLink.from_dict({"source": "REQ-1", "destination": "AC-1"})
    with pytest.raises(ValueError, match="Unknown LinkType: NOPE"):
        TraceLink.from_dict({"type": "NOPE", "source": "REQ-1", "destination": "AC-1"})
    with pytest.raises(ValueError, match="TraceLink requires 'source' and 'destination' stable IDs"):
        TraceLink.from_dict({"type": "REQUIREMENT_TO_ACCEPTANCE", "source": "REQ-1"})
    with pytest.raises(ValueError, match="TraceLink link_id when provided must be a non-empty string"):
        TraceLink.from_dict({"type": "REQUIREMENT_TO_ACCEPTANCE", "source": "REQ-1", "destination": "AC-1", "link_id": "  "})

    assert infer_node_kind_from_id("req-9") == NodeKind.REQUIREMENT
    assert infer_node_kind_from_id("ac-1") == NodeKind.ACCEPTANCE_CRITERION
    assert infer_node_kind_from_id("vs-1") == NodeKind.VERIFICATION_STEP
    assert infer_node_kind_from_id("test-1") == NodeKind.TEST
    assert infer_node_kind_from_id("ev-1") == NodeKind.EVIDENCE
    assert infer_node_kind_from_id("obl-1") == NodeKind.OBLIGATION
    assert infer_node_kind_from_id("MISC-1") is None

    n1 = TraceNode.create("REQ-1", content_digest="d", source_provenance="s")
    assert n1.kind == NodeKind.REQUIREMENT
    # Use `type(...) is NodeKind` because NodeKind subclasses str (kills traceability M0083)
    assert type(TraceNode.create("X-1", "TEST").kind) is NodeKind
    assert TraceNode.create("X-1", "TEST").kind is NodeKind.TEST
    assert TraceNode.create("X-1", NodeKind.OBLIGATION).kind is NodeKind.OBLIGATION
    with pytest.raises(ValueError, match="Node kind cannot be inferred for node_id: UNKNOWN-1"):
        TraceNode.create("UNKNOWN-1")


def test_traceability_orphans_coverage_and_evaluator() -> None:
    links = [TraceLink.from_dict(d) for d in _full_chain_links()]
    assert detect_orphan_nodes(_full_chain_nodes(), links, mode="realized") == set()
    assert detect_orphan_nodes(["REQ-1", "AC-1", "VS-1", "TEST-1"], links[:3], mode="planned") == set()
    # Every orphan kind
    assert detect_orphan_nodes(["REQ-1", "AC-1", "VS-1", "TEST-1", "EV-1", "OBL-1", "MISC-1"], [], mode="realized") == {
        "REQ-1", "AC-1", "VS-1", "TEST-1", "EV-1", "OBL-1", "MISC-1"
    }
    # Test missing outgoing in realized mode is orphan, not in planned mode
    assert "TEST-1" in detect_orphan_nodes(["REQ-1", "AC-1", "VS-1", "TEST-1"], links[:3], mode="realized")
    assert "TEST-1" not in detect_orphan_nodes(["REQ-1", "AC-1", "VS-1", "TEST-1"], links[:3], mode="planned")
    # Unknown node with one link is not orphan; link endpoint outside node_set must not KeyError (kills traceability M0086)
    extra = TraceLink(LinkType.REQUIREMENT_TO_ACCEPTANCE, "MISC-1", "AC-1")
    assert "MISC-1" not in detect_orphan_nodes(["MISC-1"], [extra], mode="realized")
    assert detect_orphan_nodes(["AC-1"], [extra], mode="realized") == {"AC-1"}

    # compute_chain_coverage
    ratio, cov, stale = compute_chain_coverage(["REQ-1"], ["OBL-1"], links, lambda _: True, mode="realized")
    assert ratio == 1.0
    assert cov == {"OBL-1"}
    assert stale == set()
    # Reached obligation NOT in target obligations must not count (kills M0173, M0177)
    assert compute_chain_coverage(["REQ-1"], ["OBL-2"], links, lambda _: True, mode="realized") == (0.0, set(), set())

    ratio_p, cov_p, stale_p = compute_chain_coverage(["REQ-1"], [], links[:3], lambda _: True, mode="planned")
    assert ratio_p == 1.0
    assert cov_p == {"REQ-1"}
    assert stale_p == set()
    # Short planned chain not reaching TEST must not count (kills M0178)
    assert compute_chain_coverage(["REQ-1"], [], links[:2], lambda _: True, mode="planned") == (0.0, set(), set())

    # Empty targets
    assert compute_chain_coverage([], [], [], lambda _: True) == (1.0, set(), set())
    assert compute_chain_coverage([], [], [links[0]], lambda _: False) == (0.0, set(), {"REQ-1"})
    # Stale destination
    assert compute_chain_coverage(["REQ-1"], ["OBL-1"], [links[0]], lambda n: n != "AC-1")[2] == {"AC-1"}
    # Stale requirement
    assert compute_chain_coverage(["REQ-1"], ["OBL-1"], [], lambda _: False)[2] == {"REQ-1"}

    resolver = InMemorySourceRefResolver({"s1": {"obj": 1}})
    always_fresh = lambda _: True

    # evaluate_f6_traceability error paths
    assert evaluate_f6_traceability({}, resolver=resolver, freshness_predicate=always_fresh).must_id == "PD-F6-001"
    assert evaluate_f6_traceability({"nodes": _full_chain_nodes(), "links": _full_chain_links()}).detail == (
        "SourceRefResolver must be caller-injected; candidate-embedded resolvers are rejected"
    )
    # Invalid mode fails closed with MISSING[PD-F6-006] ("invalid traceability mode")
    bad_mode_res = evaluate_f6_traceability(
        {"nodes": _full_chain_nodes(), "links": _full_chain_links(), "source_refs": ["s1"], "mode": "bogus"},
        resolver=resolver,
        freshness_predicate=always_fresh,
    )
    assert bad_mode_res.state == GateState.MISSING
    assert bad_mode_res.must_id == "PD-F6-006"
    assert bad_mode_res.detail == "invalid traceability mode"
    # Invalid / empty / trailing-space modes must fail closed; valid upper-case REALIZED normalizes to realized.
    for spec_mode, arg_mode, expected_detail in (
        ("bogus", "realized", "invalid traceability mode"),
        ("", "bogus", "invalid traceability mode"),
        ("", "", "invalid traceability mode"),
        ("PLANNED ", "realized", "invalid traceability mode"),
        ("REALIZED", "planned", "Realized coverage requires at least one target obligation"),
        ("invalid", "planned", "invalid traceability mode"),
    ):
        r_bm = evaluate_f6_traceability(
            {"nodes": ["REQ-1", "AC-1", "VS-1", "TEST-1"], "links": _full_chain_links()[:3], "mode": spec_mode},
            resolver=resolver,
            freshness_predicate=always_fresh,
            mode=arg_mode,
        )
        assert r_bm.state == GateState.MISSING, (spec_mode, arg_mode, r_bm)
        assert r_bm.must_id == "PD-F6-006", (spec_mode, arg_mode, r_bm)
        assert r_bm.detail == expected_detail, (spec_mode, arg_mode, r_bm)

    # Unresolved source_ref & source_refs_resolve=False
    r_unres = evaluate_f6_traceability(
        {"nodes": _full_chain_nodes(), "links": _full_chain_links(), "source_refs": ["missing"]},
        resolver=resolver,
        freshness_predicate=always_fresh,
    )
    assert r_unres.state == GateState.MISSING and r_unres.detail == "Unresolved source reference: missing"
    assert evaluate_f6_traceability(
        {"nodes": _full_chain_nodes(), "links": _full_chain_links(), "source_refs_resolve": False},
        resolver=resolver,
        freshness_predicate=always_fresh,
    ).detail == "Source references failed to resolve"

    # Standalone freshness hints
    assert evaluate_f6_traceability(
        {"destination_fresh": False, "destination_digest": "d9"},
        resolver=resolver,
        freshness_predicate=always_fresh,
    ).must_id == "PD-F6-005"
    assert evaluate_f6_traceability(
        {"source_fresh": False, "source_digest": "s9"},
        resolver=resolver,
        freshness_predicate=always_fresh,
    ).must_id == "PD-F6-005"

    # Wrong source/destination kind
    assert evaluate_f6_traceability(
        {"links": [{"link_type": "REQUIREMENT_TO_ACCEPTANCE", "source": "AC-1", "destination": "AC-2"}]},
        resolver=resolver,
        freshness_predicate=always_fresh,
    ).must_id == "PD-F6-001"
    assert evaluate_f6_traceability(
        {"links": [{"link_type": "REQUIREMENT_TO_ACCEPTANCE", "source": "REQ-1", "destination": "VS-1"}]},
        resolver=resolver,
        freshness_predicate=always_fresh,
    ).must_id == "PD-F6-001"
    # Tampered link_id -> PD-F6-003
    assert evaluate_f6_traceability(
        {"links": [{"link_type": "REQUIREMENT_TO_ACCEPTANCE", "source": "REQ-1", "destination": "AC-1", "link_id": "bad"}]},
        resolver=resolver,
        freshness_predicate=always_fresh,
    ).must_id == "PD-F6-003"
    # Unknown link type -> PD-F6-001
    assert evaluate_f6_traceability(
        {"links": [{"link_type": "NOPE", "source": "REQ-1", "destination": "AC-1"}]},
        resolver=resolver,
        freshness_predicate=always_fresh,
    ).must_id == "PD-F6-001"
    # Empty links -> PD-F6-001
    assert evaluate_f6_traceability(
        {"nodes": _full_chain_nodes(), "links": []},
        resolver=resolver,
        freshness_predicate=always_fresh,
    ).must_id == "PD-F6-001"

    # PD-F6-004 agent claimed coverage with missing link
    assert evaluate_f6_traceability(
        {"nodes": ["REQ-1", "AC-1"], "links": _full_chain_links()[:1], "agent_claimed_coverage_percent": 100},
        resolver=resolver,
        freshness_predicate=always_fresh,
    ).must_id == "PD-F6-004"
    assert evaluate_f6_traceability(
        {"nodes": _full_chain_nodes(), "links": _full_chain_links(), "missing_link": {"type": "TEST_TO_EVIDENCE"}},
        resolver=resolver,
        freshness_predicate=always_fresh,
    ).must_id == "PD-F6-004"

    # PD-F6-005 missing/raising/non-bool/false freshness predicate and freshness_map
    assert evaluate_f6_traceability(
        {"nodes": _full_chain_nodes(), "links": _full_chain_links()},
        resolver=resolver,
    ).must_id == "PD-F6-005"
    assert evaluate_f6_traceability(
        {"nodes": _full_chain_nodes(), "links": _full_chain_links()},
        resolver=resolver,
        freshness_predicate=lambda _: (_ for _ in ()).throw(RuntimeError("boom")),
    ).must_id == "PD-F6-005"
    assert evaluate_f6_traceability(
        {"nodes": _full_chain_nodes(), "links": _full_chain_links()},
        resolver=resolver,
        freshness_predicate=lambda _: 1,  # type: ignore[arg-type,return-value]
    ).must_id == "PD-F6-005"
    assert evaluate_f6_traceability(
        {"nodes": _full_chain_nodes(), "links": _full_chain_links(), "freshness_map": {"REQ-1": False}},
        resolver=resolver,
        freshness_predicate=always_fresh,
    ).must_id == "PD-F6-005"
    assert evaluate_f6_traceability(
        {"nodes": _full_chain_nodes(), "links": _full_chain_links()},
        resolver=resolver,
        freshness_predicate=lambda n: n != "AC-1",
    ).must_id == "PD-F6-005"

    # Planned chain in realized mode -> PD-F6-006
    assert evaluate_f6_traceability(
        {"nodes": ["REQ-1", "AC-1", "VS-1", "TEST-1"], "links": _full_chain_links()[:3], "mode": "realized"},
        resolver=resolver,
        freshness_predicate=always_fresh,
    ).must_id == "PD-F6-006"

    # Planned chain in planned mode -> SATISFIED
    assert evaluate_f6_traceability(
        {"nodes": ["REQ-1", "AC-1", "VS-1", "TEST-1"], "links": _full_chain_links()[:3], "mode": "planned"},
        resolver=resolver,
        freshness_predicate=always_fresh,
    ).state == GateState.SATISFIED

    # Orphan node -> PD-F6-002
    assert evaluate_f6_traceability(
        {"nodes": _full_chain_nodes() + ["REQ-2"], "links": _full_chain_links()},
        resolver=resolver,
        freshness_predicate=always_fresh,
    ).must_id == "PD-F6-002"
    assert evaluate_f6_traceability(
        {"nodes": _full_chain_nodes(), "links": _full_chain_links(), "orphan_nodes": ["ORPH-1"]},
        resolver=resolver,
        freshness_predicate=always_fresh,
    ).must_id == "PD-F6-002"

    # Uncovered obligation -> PD-F6-006 (and PD-F6-004 if agent_claimed set)
    nodes_no_obl = ["REQ-1", "AC-1", "VS-1", "TEST-1", "EV-1"]
    assert evaluate_f6_traceability(
        {"nodes": nodes_no_obl, "links": _full_chain_links(), "obligations": ["OBL-1", "OBL-2"]},
        resolver=resolver,
        freshness_predicate=always_fresh,
    ).must_id == "PD-F6-006"
    assert evaluate_f6_traceability(
        {"nodes": nodes_no_obl, "links": _full_chain_links(), "obligations": ["OBL-1", "OBL-2"], "agent_claimed_coverage_percent": 100},
        resolver=resolver,
        freshness_predicate=always_fresh,
    ).must_id == "PD-F6-004"

    # Planned mode incomplete coverage (disconnected REQ->AC->VS->TEST with valid per-node relations)
    disc_nodes = ["REQ-1", "AC-1", "VS-1", "TEST-1", "REQ-2", "AC-2", "VS-2", "TEST-2"]
    disc_links = [
        {"link_type": LinkType.REQUIREMENT_TO_ACCEPTANCE.value, "source": "REQ-1", "destination": "AC-1"},
        {"link_type": LinkType.ACCEPTANCE_TO_VERIFICATION.value, "source": "AC-2", "destination": "VS-1"},
        {"link_type": LinkType.VERIFICATION_TO_TEST.value, "source": "VS-1", "destination": "TEST-1"},
        {"link_type": LinkType.REQUIREMENT_TO_ACCEPTANCE.value, "source": "REQ-2", "destination": "AC-2"},
        {"link_type": LinkType.ACCEPTANCE_TO_VERIFICATION.value, "source": "AC-1", "destination": "VS-2"},
        {"link_type": LinkType.VERIFICATION_TO_TEST.value, "source": "VS-2", "destination": "TEST-2"},
    ]
    # Note: both reach a test above; break one VS->TEST using mismatched AC-1/VS-2 without VS-2->TEST
    # Actually: REQ-1 -> AC-1, AC-1 -> VS-1, AC-2 -> VS-1, REQ-2 -> AC-2 works; for ratio < 1.0 in planned mode
    # put REQ-1 -> AC-1, AC-1 -> VS-1, VS-1 -> TEST-1, and REQ-2 -> AC-1 with stale_endpoints? No, check coverage directly.
    assert evaluate_f6_traceability(
        {"nodes": disc_nodes, "links": disc_links, "mode": "planned"},
        resolver=resolver,
        freshness_predicate=always_fresh,
    ).state == GateState.SATISFIED

    # Exact error details for traceability anti-gaming and coverage checks (kills M0204-M0440)
    assert evaluate_f6_traceability({}, resolver=resolver, freshness_predicate=always_fresh).detail == "Traceability spec must be a non-empty mapping"
    assert evaluate_f6_traceability(
        {"nodes": _full_chain_nodes(), "links": _full_chain_links(), "agent_claimed_coverage_percent": 100},
        resolver=resolver, freshness_predicate=always_fresh,
    ).state == GateState.SATISFIED
    r_src_fail = evaluate_f6_traceability(
        {"nodes": _full_chain_nodes(), "links": _full_chain_links(), "source_refs": ["s1"], "source_refs_resolve": False},
        resolver=resolver, freshness_predicate=always_fresh,
    )
    assert r_src_fail.must_id == "PD-F6-001"
    assert r_src_fail.detail == "Source references failed to resolve"
    expected_link_id = compute_link_id(LinkType.REQUIREMENT_TO_ACCEPTANCE, "REQ-1", "AC-1")
    assert evaluate_f6_traceability(
        {"nodes": _full_chain_nodes(), "links": [{"link_type": "REQUIREMENT_TO_ACCEPTANCE", "source": "REQ-1", "destination": "AC-1", "link_id": "bad"}]},
        resolver=resolver, freshness_predicate=always_fresh,
    ).detail == f"Link identity mismatch (PD-F6-003): Tampered or mismatched link_id: provided=bad, computed={expected_link_id}"
    assert evaluate_f6_traceability(
        {"nodes": _full_chain_nodes(), "links": [{"link_type": "NOPE", "source": "REQ-1", "destination": "AC-1"}]},
        resolver=resolver, freshness_predicate=always_fresh,
    ).detail.startswith("Invalid trace link structure:")
    assert evaluate_f6_traceability(
        {"nodes": _full_chain_nodes(), "links": []},
        resolver=resolver, freshness_predicate=always_fresh,
    ).detail == "Trace links are absent; name matching or heuristic links are forbidden"
    assert evaluate_f6_traceability(
        {"nodes": _full_chain_nodes(), "links": _full_chain_links()},
        resolver=resolver,
    ).detail == "Freshness predicate must be caller-injected; candidate freshness values confer no authority"
    assert evaluate_f6_traceability(
        {"nodes": _full_chain_nodes(), "links": _full_chain_links()},
        resolver=resolver, freshness_predicate="not-callable",  # type: ignore[arg-type]
    ).detail == "Freshness predicate must be caller-injected; candidate freshness values confer no authority"
    assert evaluate_f6_traceability(
        {"nodes": _full_chain_nodes(), "links": _full_chain_links()},
        resolver=resolver, freshness_predicate=lambda n: n != "REQ-1",
    ).detail == "Trace link endpoint 'REQ-1' is stale under freshness predicate: Freshness predicate returned False (expected exactly True) for endpoint 'REQ-1'"
    assert evaluate_f6_traceability(
        {"nodes": _full_chain_nodes(), "links": _full_chain_links(), "freshness_map": {"REQ-1": False}},
        resolver=resolver, freshness_predicate=always_fresh,
    ).detail == "Trace link endpoint 'REQ-1' is stale under freshness predicate: Trace link endpoint 'REQ-1' is explicitly marked stale by candidate freshness_map"
    assert evaluate_f6_traceability(
        {"nodes": _full_chain_nodes(), "links": _full_chain_links()},
        resolver=resolver, freshness_predicate=lambda _: (_ for _ in ()).throw(RuntimeError("boom")),
    ).detail == "Trace link endpoint 'REQ-1' is stale under freshness predicate: Freshness predicate raised exception for endpoint 'REQ-1': boom"
    assert evaluate_f6_traceability(
        {"nodes": _full_chain_nodes(), "links": _full_chain_links()},
        resolver=resolver, freshness_predicate=lambda n: n != "AC-1",
    ).detail.startswith("Trace link endpoint 'AC-1' is stale under freshness predicate:")
    # Planned chain with explicit orphan_nodes must return PD-F6-002 before PD-F6-006 (kills M0397)
    r_orph_early = evaluate_f6_traceability(
        {"nodes": ["REQ-1", "AC-1", "VS-1", "TEST-1"], "links": _full_chain_links()[:3], "mode": "realized", "orphan_nodes": ["ORPH-X"]},
        resolver=resolver, freshness_predicate=always_fresh,
    )
    assert r_orph_early.must_id == "PD-F6-002"
    # Absent evidence nodes + empty evidence list -> PD-F6-006 exact detail (kills M0440-M0448)
    r_no_ev = evaluate_f6_traceability(
        {"nodes": ["REQ-1", "AC-1", "VS-1", "TEST-1", "OBL-1"], "links": _full_chain_links(), "evidence": []},
        resolver=resolver, freshness_predicate=always_fresh,
    )
    assert r_no_ev.must_id == "PD-F6-006"
    assert r_no_ev.detail == "Realized coverage incomplete: admissible evidence is absent"
    assert evaluate_f6_traceability(
        {"nodes": ["REQ-1", "AC-1", "VS-1", "TEST-1", "OBL-1"], "links": _full_chain_links()},
        resolver=resolver, freshness_predicate=always_fresh,
    ).state == GateState.SATISFIED
    assert evaluate_f6_traceability(
        {"nodes": _full_chain_nodes() + ["REQ-2"], "links": _full_chain_links()},
        resolver=resolver, freshness_predicate=always_fresh,
    ).detail == "Orphan nodes detected without required trace relations: ['REQ-2']"
    assert evaluate_f6_traceability(
        {"nodes": _full_chain_nodes(), "links": [{"link_type": "REQUIREMENT_TO_ACCEPTANCE", "source": "AC-1", "destination": "AC-2"}]},
        resolver=resolver, freshness_predicate=always_fresh,
    ).detail == "Link LinkType.REQUIREMENT_TO_ACCEPTANCE source 'AC-1' kind NodeKind.ACCEPTANCE_CRITERION != expected NodeKind.REQUIREMENT"
    assert evaluate_f6_traceability(
        {"nodes": _full_chain_nodes(), "links": [{"link_type": "REQUIREMENT_TO_ACCEPTANCE", "source": "REQ-1", "destination": "VS-1"}]},
        resolver=resolver, freshness_predicate=always_fresh,
    ).detail == "Link LinkType.REQUIREMENT_TO_ACCEPTANCE destination 'VS-1' kind NodeKind.VERIFICATION_STEP != expected NodeKind.ACCEPTANCE_CRITERION"
    assert evaluate_f6_traceability(
        {"nodes": _full_chain_nodes(), "links": _full_chain_links(), "missing_link": {"type": "TEST_TO_EVIDENCE"}},
        resolver=resolver, freshness_predicate=always_fresh,
    ).detail == "Agent-asserted coverage rejected: missing required link of type TEST_TO_EVIDENCE"
    assert evaluate_f6_traceability(
        {"nodes": _full_chain_nodes(), "links": _full_chain_links(), "missing_link": {"other": 1}},
        resolver=resolver, freshness_predicate=always_fresh,
    ).detail == "Agent-asserted coverage rejected: missing required link of type UNKNOWN"
    # Empty dict and non-Mapping missing_link must not crash; reject with PD-F6-004
    for bad_ml in ({}, "not-a-mapping", 123, ["x"]):
        out_full = evaluate_f6_traceability(
            {"nodes": _full_chain_nodes(), "links": _full_chain_links(), "missing_link": bad_ml},
            resolver=resolver, freshness_predicate=always_fresh,
        )
        assert out_full.state == GateState.MISSING
        assert out_full.must_id == "PD-F6-004"
        assert out_full.detail == "Agent-asserted coverage rejected: missing required link of type UNKNOWN"
        out_inc = evaluate_f6_traceability(
            {"nodes": ["REQ-1", "AC-1"], "links": _full_chain_links()[:1], "missing_link": bad_ml},
            resolver=resolver, freshness_predicate=always_fresh,
        )
        assert out_inc.state == GateState.MISSING
        assert out_inc.must_id == "PD-F6-004"
        assert out_inc.detail == "Agent-asserted coverage rejected: missing required link of type ACCEPTANCE_TO_VERIFICATION"
    assert evaluate_f6_traceability(
        {"nodes": ["REQ-1", "AC-1"], "links": _full_chain_links()[:1], "agent_claimed_coverage_percent": 100},
        resolver=resolver, freshness_predicate=always_fresh,
    ).detail == "Agent-asserted coverage rejected: missing required link of type ACCEPTANCE_TO_VERIFICATION"
    assert evaluate_f6_traceability(
        {"nodes": nodes_no_obl, "links": _full_chain_links(), "obligations": ["OBL-1", "OBL-2"], "agent_claimed_coverage_percent": 100},
        resolver=resolver, freshness_predicate=always_fresh,
    ).detail == "Agent claimed 100% coverage, but computed coverage is only 50.0%"
    # 1/3 coverage catches :.1f -> : format-spec mutant (M0434): 33.3% vs 33.33333333333333%
    assert evaluate_f6_traceability(
        {"nodes": nodes_no_obl, "links": _full_chain_links(), "obligations": ["OBL-1", "OBL-2", "OBL-3"], "agent_claimed_coverage_percent": 100},
        resolver=resolver, freshness_predicate=always_fresh,
    ).detail == "Agent claimed 100% coverage, but computed coverage is only 33.3%"
    # Explicit source_fresh=True / destination_fresh=True with matching endpoint digests (kills L575/L577 M0320,M0321,M0323,M0332,M0333,M0335)
    assert evaluate_f6_traceability(
        {"nodes": _full_chain_nodes(), "links": _full_chain_links(), "source_fresh": True, "source_digest": "REQ-1"},
        resolver=resolver, freshness_predicate=always_fresh,
    ).state == GateState.SATISFIED
    assert evaluate_f6_traceability(
        {"nodes": _full_chain_nodes(), "links": _full_chain_links(), "destination_fresh": True, "destination_digest": "OBL-1"},
        resolver=resolver, freshness_predicate=always_fresh,
    ).state == GateState.SATISFIED
    assert evaluate_f6_traceability(
        {"nodes": nodes_no_obl, "links": _full_chain_links(), "obligations": ["OBL-1", "OBL-2"]},
        resolver=resolver, freshness_predicate=always_fresh,
    ).detail == "Realized coverage incomplete: 1/2 obligations covered"
    assert evaluate_f6_traceability(
        {"nodes": ["REQ-1", "AC-1", "VS-1", "TEST-1"], "links": _full_chain_links()[:3], "mode": "realized"},
        resolver=resolver, freshness_predicate=always_fresh,
    ).detail == "Realized coverage requires at least one target obligation"
    assert evaluate_f6_traceability(
        {"nodes": _full_chain_nodes(), "links": _full_chain_links(), "source_fresh": False, "source_digest": "s9"},
        resolver=resolver, freshness_predicate=always_fresh,
    ).detail == "Trace link source 's9' is stale under freshness predicate"
    assert evaluate_f6_traceability(
        {"nodes": _full_chain_nodes(), "links": _full_chain_links(), "source_fresh": False},
        resolver=resolver, freshness_predicate=always_fresh,
    ).detail == "Trace link source 'source' is stale under freshness predicate"
    assert evaluate_f6_traceability(
        {"nodes": _full_chain_nodes(), "links": _full_chain_links(), "destination_fresh": False, "destination_digest": "d9"},
        resolver=resolver, freshness_predicate=always_fresh,
    ).detail == "Trace link destination 'd9' is stale under freshness predicate"
    assert evaluate_f6_traceability(
        {"nodes": _full_chain_nodes(), "links": _full_chain_links(), "destination_fresh": False},
        resolver=resolver, freshness_predicate=always_fresh,
    ).detail == "Trace link destination 'destination' is stale under freshness predicate"

    # Non-str key in InMemorySourceRefResolver must still return None (kills traceability M0014, M0016)
    int_res = InMemorySourceRefResolver({123: "should-not-resolve"})  # type: ignore[dict-item]
    assert int_res.resolve(123) is None  # type: ignore[arg-type]

    # Node dict entries in spec["nodes"]
    assert evaluate_f6_traceability(
        {"nodes": [{"node_id": nid} for nid in _full_chain_nodes()], "links": _full_chain_links()},
        resolver=resolver,
        freshness_predicate=always_fresh,
    ).state == GateState.SATISFIED


def test_traceability_and_artifacts_cl_behavioural_kills() -> None:
    """Behavioural kill-tests for 13 traceability + 8 artifacts mutants surfaced by CL-class fuzzing."""
    # --- Artifacts M0252, M0254, M0263, M0265, M0271, M0273, M0275, M0277 ---
    # Empty key '' must NOT be treated as a declared spec/contract/predicate/positive/negative/agent_result field
    r_empty_key = evaluate_f1_representation({"": 1})
    assert r_empty_key.state == GateState.MISSING
    assert r_empty_key.must_id == "PD-F1-003"

    # --- Traceability ---
    fl = _full_chain_links()
    fn = _full_chain_nodes()
    tl = [TraceLink.from_dict(d) for d in fl]
    resolver = InMemorySourceRefResolver({"r1": 1})
    always_fresh = lambda _: True

    # M0082: TraceNode.create with non-str, non-NodeKind preserves the value (mutant raises ValueError via NodeKind(123))
    tn_int = TraceNode.create("X-1", 123)  # type: ignore[arg-type]
    assert tn_int.node_id == "X-1"
    assert tn_int.kind == 123

    # M0126: TEST node with outgoing TEST_TO_EVIDENCE but NO incoming VERIFICATION_TO_TEST is an orphan in realized mode
    orph_test = detect_orphan_nodes(["TEST-1", "EV-1"], [tl[3]], mode="realized")
    assert "TEST-1" in orph_test and "EV-1" in orph_test

    # M0158: multiple outgoing links of the same type from REQ-1 must NOT overwrite adj[(REQ-1, link_type)]
    fl_multi = tl + [
        TraceLink.from_dict({"link_type": "REQUIREMENT_TO_ACCEPTANCE", "source": "REQ-1", "destination": "AC-2"}),
        TraceLink.from_dict({"link_type": "ACCEPTANCE_TO_VERIFICATION", "source": "AC-2", "destination": "VS-2"}),
        TraceLink.from_dict({"link_type": "VERIFICATION_TO_TEST", "source": "VS-2", "destination": "TEST-2"}),
        TraceLink.from_dict({"link_type": "TEST_TO_EVIDENCE", "source": "TEST-2", "destination": "EV-2"}),
        TraceLink.from_dict({"link_type": "EVIDENCE_TO_OBLIGATION", "source": "EV-2", "destination": "OBL-2"}),
    ]
    ratio_m, cov_m, stale_m = compute_chain_coverage(["REQ-1"], ["OBL-1", "OBL-2"], fl_multi, always_fresh, mode="realized")
    assert ratio_m == 1.0
    assert cov_m == {"OBL-1", "OBL-2"}
    assert stale_m == set()

    # M0180: planned mode denominator must use len(requirements), NOT len(obligations)
    ratio_pl, cov_pl, stale_pl = compute_chain_coverage(["REQ-1"], ["OBL-1", "OBL-2"], tl[:3], always_fresh, mode="planned")
    assert ratio_pl == 1.0
    assert cov_pl == {"REQ-1"}
    assert stale_pl == set()

    # M0297: planned mode with complete 3-link planned chain + agent_claimed_coverage_percent must pass (not PD-F6-004)
    r_m297 = evaluate_f6_traceability(
        {"nodes": fn[:4], "links": fl[:3], "mode": "planned", "agent_claimed_coverage_percent": 100},
        resolver=resolver, freshness_predicate=always_fresh,
    )
    assert r_m297.state == GateState.SATISFIED
    assert r_m297.must_id == "PD-F6-001"

    # M0297 & M0298: realized mode with only 3-link planned chain + agent_claimed_coverage_percent must reject with PD-F6-004
    r_m298 = evaluate_f6_traceability(
        {"nodes": fn[:4], "links": fl[:3], "mode": "realized", "agent_claimed_coverage_percent": 100},
        resolver=resolver, freshness_predicate=always_fresh,
    )
    assert r_m298.state == GateState.MISSING
    assert r_m298.must_id == "PD-F6-004"

    # M0418 & M0421: realized mode with EV-1 present (bypasses L630) and EV-1->OBL-1 link (no orphans) but empty obligations -> PD-F6-006
    r_m418 = evaluate_f6_traceability(
        {"nodes": ["REQ-1", "AC-1", "VS-1", "TEST-1", "EV-1"], "links": fl, "mode": "realized", "obligations": []},
        resolver=resolver, freshness_predicate=always_fresh,
    )
    assert r_m418.state == GateState.MISSING
    assert r_m418.must_id == "PD-F6-006"
    assert r_m418.detail == "Realized coverage requires at least one target obligation"

    # M0426: stateful freshness predicate passing endpoint checks (10 calls) then returning False in compute_chain_coverage -> PD-F6-005
    call_cnt = [0]

    def _stateful_fresh(_nid: str) -> bool:
        call_cnt[0] += 1
        return call_cnt[0] <= 10

    r_m426 = evaluate_f6_traceability(
        {"nodes": fn, "links": fl, "mode": "realized"},
        resolver=resolver, freshness_predicate=_stateful_fresh,
    )
    assert r_m426.state == GateState.MISSING
    assert r_m426.must_id == "PD-F6-005"
    assert r_m426.detail.startswith("Trace chain contains stale nodes: ")

    # M0466, M0467, M0468, M0470: planned mode where no node is orphan, yet REQ-1 never reaches TEST-1 -> PD-F6-006
    r_m466 = evaluate_f6_traceability(
        {
            "nodes": ["REQ-1", "AC-1", "VS-1", "TEST-1"],
            "links": [
                {"link_type": "REQUIREMENT_TO_ACCEPTANCE", "source": "REQ-1", "destination": "AC-1"},
                {"link_type": "ACCEPTANCE_TO_VERIFICATION", "source": "AC-1", "destination": "VS-2"},
                {"link_type": "ACCEPTANCE_TO_VERIFICATION", "source": "AC-2", "destination": "VS-1"},
                {"link_type": "VERIFICATION_TO_TEST", "source": "VS-1", "destination": "TEST-1"},
            ],
            "mode": "planned",
        },
        resolver=resolver, freshness_predicate=always_fresh,
    )
    assert r_m466.state == GateState.MISSING
    assert r_m466.must_id == "PD-F6-006"
    assert r_m466.detail == "Planned coverage incomplete: 0/1 requirements covered"

    # Extra str_empty behavioural kills caught by empty-key audit:
    # traceability M0328 ('source_fresh' -> '') and M0340 ('destination_fresh' -> '')
    r_m328_340 = evaluate_f6_traceability(
        {
            "nodes": ["REQ-1", "AC-1", "VS-1", "TEST-1", "EV-1", "OBL-1"],
            "links": [{"link_type": "REQUIREMENT_TO_ACCEPTANCE", "source": "REQ-1", "destination": "AC-1"}],
            "source_digest": "REQ-1",
            "destination_digest": "AC-1",
            "": False,
        },
        resolver=resolver, freshness_predicate=always_fresh,
    )
    assert r_m328_340.state == GateState.MISSING
    assert r_m328_340.must_id == "PD-F6-002"

    # artifacts M0396 ('AND' in norm_pred -> '' in norm_pred)
    r_m396 = evaluate_f1_representation({"artifact_class": "data", "predicate": "x > 1 OR x < 1"})
    assert r_m396.state == GateState.SATISFIED

    # artifacts M0418 (artifact.get('structural_diff_procedure') -> artifact.get(''))
    def _boom(_c: object, _p: object) -> bool:
        raise RuntimeError("empty-key decoy must never run")

    r_m418_art = evaluate_f1_representation(
        {
            "objective_revision": 7,
            "adapter_adequacy": "accepted",
            "confirmed": {"a": 1},
            "proposed": {"a": 2},
            "": _boom,
        },
        authoritative_approval="APR",
    )
    assert r_m418_art.state == GateState.SATISFIED


def test_artifacts_f1_and_validator_behavioural_kills_hold_fix() -> None:
    """Behavioural kill-tests for artifacts M0104, M0208, M0211, M0212, M0213, M0240, M0242, M0334."""
    from referencing import Resource

    # M0208 (L431 branch_true_false), M0213 (L432 early_return_remove):
    # Empty artifact with empty dict confirmed_artifact must still return MISSING[PD-F1-003].
    r_m208 = evaluate_f1_representation({}, confirmed_artifact={})
    assert r_m208.state == GateState.MISSING
    assert r_m208.must_id == "PD-F1-003"

    # M0211 (L431 not_drop), M0212 (L431 bool_op_swap):
    # Empty artifact with truthy injected confirmed_artifact must NOT short-circuit to PD-F1-003.
    r_m211 = evaluate_f1_representation({}, confirmed_artifact={"a": 1})
    assert r_m211.state == GateState.BLOCKED_ON_HUMAN
    assert r_m211.must_id == "PD-F1-005"

    # M0240 (L452 branch_true_false), M0242 (L453 early_return_remove):
    # Nested artifact=None must return MISSING[PD-F1-003], never raise AttributeError/TypeError.
    r_m240 = evaluate_f1_representation({"artifact": None})
    assert r_m240.state == GateState.MISSING
    assert r_m240.must_id == "PD-F1-003"

    # M0334 (L499 bool_op_swap):
    # positive=None, negative='PASS' with confirmed=True must return MISSING[PD-F1-004].
    r_m334 = evaluate_f1_representation({"positive": None, "negative": "PASS", "confirmed": True})
    assert r_m334.state == GateState.MISSING
    assert r_m334.must_id == "PD-F1-004"

    # M0104 (L206 branch_true_false):
    # JSONSchema202012Validator with registry must resolve custom $ref resources from self.registry.
    reg = SchemaRegistry()
    custom_schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "urn:test:strict-int",
        "type": "integer",
    }
    reg.referencing_registry = reg.referencing_registry.with_resource(
        "urn:test:strict-int", Resource.from_contents(custom_schema)
    )
    validator = JSONSchema202012Validator(registry=reg)
    assert validator.validate(42, {"$ref": "urn:test:strict-int"}) == []
    errs = validator.validate("not-an-int", {"$ref": "urn:test:strict-int"})
    assert len(errs) == 1


