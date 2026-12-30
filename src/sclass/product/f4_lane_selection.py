"""Authoritative Lane Selection Engine (F4) for S-Class Product Layer.

Implements normative requirements for Phase F4:
- PD-F4-001: Deterministic lane selection from canonical depth dimensions, change flags, critical policy, and Micro eligibility.
- PD-F4-002: Critical lane application at D4/D5 or critical flag; Micro eligibility checks; lower requested lane fails closed (MISSING[PD-F4-002]).
- PD-F4-003: Non-reduction of depth floor and preservation of applicable F1 representation obligations (consumes evaluate_f1_representation).
- PD-F4-004: Assignment budget, adapter resource class, and interruption default by depth level.
- PD-F4-005: Canonical profile revision and authorized Decision escalation storage for replayable escalation.
- PD-F4-006: Adaptive-depth precedence (policy floor override) and depth-to-independence alignment with PD-F1-002.
"""
from __future__ import annotations

import enum
from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple, Union

from sclass.product.artifacts import (
    QUALIFIED_EVALUATOR_BOUNDARY as ARTIFACTS_BOUNDARY,
    evaluate_f1_representation,
)
from sclass.product.gate import GateOutput, GateState

from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY

__all__ = [
    "QUALIFIED_EVALUATOR_BOUNDARY",
    "Lane",
    "DepthLevel",
    "BudgetTriple",
    "EscalationRecord",
    "BUDGET_TABLE",
    "INDEPENDENCE_FLOOR_TABLE",
    "INDEPENDENCE_FLOOR_DIMENSIONS",
    "required_independence_dimensions",
    "compute_lane",
    "resolve_effective_depth",
    "get_depth_budget",
    "record_lane_escalation",
    "replay_lane",
    "evaluate_f4_lane_selection",
]


class Lane(str, enum.Enum):
    """Execution lanes ordered by ceremony and rigor."""
    MICRO = "MICRO"
    STANDARD = "STANDARD"
    CRITICAL = "CRITICAL"

    @property
    def rank(self) -> int:
        ranks = {Lane.MICRO: 0, Lane.STANDARD: 1, Lane.CRITICAL: 2}
        return ranks[self]

    def __lt__(self, other: Any) -> bool:
        if isinstance(other, Lane):
            return self.rank < other.rank
        if isinstance(other, str):
            return self.rank < Lane(other.upper()).rank
        return NotImplemented

    def __le__(self, other: Any) -> bool:
        if isinstance(other, Lane):
            return self.rank <= other.rank
        if isinstance(other, str):
            return self.rank <= Lane(other.upper()).rank
        return NotImplemented

    def __gt__(self, other: Any) -> bool:
        if isinstance(other, Lane):
            return self.rank > other.rank
        if isinstance(other, str):
            return self.rank > Lane(other.upper()).rank
        return NotImplemented

    def __ge__(self, other: Any) -> bool:
        if isinstance(other, Lane):
            return self.rank >= other.rank
        if isinstance(other, str):
            return self.rank >= Lane(other.upper()).rank
        return NotImplemented


class DepthLevel(str, enum.Enum):
    """Depth levels D0 through D5."""
    D0 = "D0"
    D1 = "D1"
    D2 = "D2"
    D3 = "D3"
    D4 = "D4"
    D5 = "D5"

    @property
    def level(self) -> int:
        levels = {"D0": 0, "D1": 1, "D2": 2, "D3": 3, "D4": 4, "D5": 5}
        return levels[self.value]


@dataclass(frozen=True)
class BudgetTriple:
    """Declared budget triple per depth level (PD-F4-004)."""
    depth: str
    max_assignments: int
    adapter_resource_limits_class: str
    interruption_budget: int


@dataclass(frozen=True)
class EscalationRecord:
    """Canonical escalation record for replayability (PD-F4-005)."""
    canonical_profile_revision: int
    prior_lane: str
    escalated_lane: str
    reason: str
    authorized_decision: Optional[str] = None


BUDGET_TABLE: Dict[str, BudgetTriple] = {
    "D0": BudgetTriple("D0", 32, "EVAL-TINY", 0),
    "D1": BudgetTriple("D1", 128, "EVAL-SMALL", 0),
    "D2": BudgetTriple("D2", 1024, "EVAL-MEDIUM", 1),
    "D3": BudgetTriple("D3", 8192, "EVAL-LARGE", 2),
    "D4": BudgetTriple("D4", 65536, "EVAL-CRITICAL", 3),
    "D5": BudgetTriple("D5", 262144, "EVAL-CRITICAL-PLUS", 4),
}

INDEPENDENCE_FLOOR_TABLE: Dict[str, str] = {
    "D0": "Record applicable common-cause dimensions; no additional independent verifier floor unless policy requires it.",
    "D1": "Track model/provider/version and context lineage.",
    "D2": "Require separation across model/provider/version and prompt/context/toolchain.",
    "D3": "Require D2 plus execution-environment separation.",
    "D4": "Require D3 plus common-test-generation separation and a qualified independent verifier where required by the obligation.",
    "D5": "Require all D4 dimensions plus human/policy control at the critical gate when applicable.",
}

# Ruling B7-R7 (DEBT-25): numeric count of independence dimensions required to be SEPARATED
# per depth from INDEPENDENCE_FLOOR_TABLE (Master L588 / L2146 prose).
INDEPENDENCE_FLOOR_DIMENSIONS: Dict[str, int] = {
    "D0": 0,  # D0: record applicable common-cause dimensions; no separation floor unless policy requires.
    "D1": 0,  # D1: tracking only (model/provider/version and context lineage).
    "D2": 2,  # D2: separate model/provider/version and prompt/context/toolchain.
    "D3": 3,  # D3: D2 + execution-environment separation.
    "D4": 4,  # D4: D3 + common-test-generation / qualified independent verifier separation.
    "D5": 5,  # D5: D4 + human/policy control at the critical gate.
}


def required_independence_dimensions(depth: Union[str, DepthLevel]) -> int:
    """Return the B7-R7 numeric independence floor for depth D0..D5."""
    n = _parse_depth_value(depth)
    return INDEPENDENCE_FLOOR_DIMENSIONS[f"D{n}"]


def _parse_depth_value(val: Any) -> int:
    """Parse a depth level (DepthLevel/Enum or 'D0'..'D5'/digit str '0'..'5') fail-closed."""
    if isinstance(val, enum.Enum):
        val = val.value
    if isinstance(val, bool):
        raise ValueError(f"Invalid depth value (bool not allowed): {val!r}")
    if isinstance(val, int):
        raise ValueError(f"Invalid depth value (int not allowed; use DepthLevel or 'D0'..'D5'): {val!r}")
    if isinstance(val, str):
        s = val.strip().upper()
        if s.startswith("D") and s[1:].isdigit():
            n = int(s[1:])
        elif s.isdigit():
            n = int(s)
        else:
            raise ValueError(f"Invalid depth value: {val!r}")
        if not (0 <= n <= 5):
            raise ValueError(f"Invalid depth value (out of range D0..D5): {val!r}")
        return n
    raise ValueError(f"Invalid depth value: {val!r}")


def resolve_effective_depth(
    profile_derived_depth: Union[str, DepthLevel],
    policy_floor: Union[str, DepthLevel],
) -> Tuple[str, str]:
    """Resolves effective depth honoring policy floor precedence (PD-F4-006)."""
    p_val = _parse_depth_value(profile_derived_depth)
    f_val = _parse_depth_value(policy_floor)
    eff_val = max(p_val, f_val)
    eff_str = f"D{eff_val}"
    ind_floor = INDEPENDENCE_FLOOR_TABLE.get(eff_str, INDEPENDENCE_FLOOR_TABLE["D0"])
    return eff_str, ind_floor


def get_depth_budget(depth: Union[str, DepthLevel]) -> BudgetTriple:
    """Looks up declared assignment budget triple by depth level (PD-F4-004)."""
    raw = depth.value if isinstance(depth, enum.Enum) else depth
    if isinstance(raw, str):
        s = raw.strip().upper()
        if s in BUDGET_TABLE:
            return BUDGET_TABLE[s]
    n = _parse_depth_value(raw)
    key = f"D{min(5, max(0, n))}"
    return BUDGET_TABLE[key]


def compute_lane(
    payload: Mapping[str, Any],
    policy_floor: Optional[str] = None,
) -> Lane:
    """Computes deterministic lane from canonical inputs (PD-F4-001, PD-F4-002, PD-F4-006)."""
    depth_dims = payload.get("depth_dimensions", {})
    if not isinstance(depth_dims, dict):
        depth_dims = {}

    max_dim_val = 0
    for dim_name, dim_val in depth_dims.items():
        val = _parse_depth_value(dim_val)
        if val > max_dim_val:
            max_dim_val = val

    if "profile_derived_depth" in payload:
        p_val = _parse_depth_value(payload["profile_derived_depth"])
        if p_val > max_dim_val:
            max_dim_val = p_val
    if policy_floor:
        f_val = _parse_depth_value(policy_floor)
        if f_val > max_dim_val:
            max_dim_val = f_val
    elif "policy_floor" in payload:
        f_val = _parse_depth_value(payload["policy_floor"])
        if f_val > max_dim_val:
            max_dim_val = f_val

    critical_flag = bool(payload.get("critical_flag", False))
    security_change = bool(payload.get("security_change", False))
    policy_critical_predicate = bool(payload.get("policy_critical_predicate", False))

    if max_dim_val >= 4 or critical_flag or security_change or policy_critical_predicate:
        return Lane.CRITICAL

    if max_dim_val <= 1:
        is_micro_eligible = True

        risk_tier = str(payload.get("risk_tier", "LOW")).upper()
        if risk_tier != "LOW":
            is_micro_eligible = False

        failure_impact = str(payload.get("failure_impact", "LOW")).upper()
        if failure_impact != "LOW":
            is_micro_eligible = False

        reg_sens = str(payload.get("regulatory_sensitivity", "NONE")).upper()
        if reg_sens != "NONE":
            is_micro_eligible = False

        req_ind = str(payload.get("required_independence", "NONE")).upper()
        if req_ind != "NONE":
            is_micro_eligible = False

        if payload.get("irreversibility", False):
            is_micro_eligible = False

        if payload.get("rollback_capability") is not True:
            is_micro_eligible = False

        if payload.get("estimated_files", 0) > 2:
            is_micro_eligible = False

        if payload.get("modules", 0) > 1:
            is_micro_eligible = False

        sec_sens = str(payload.get("security_sensitivity", "NONE")).upper()
        if sec_sens != "NONE":
            is_micro_eligible = False

        cs = payload.get("change_surface", {})
        if isinstance(cs, dict):
            if any(cs.get(k, 0) > 0 for k in ("apis", "databases", "schemas", "external_integrations", "deployment_surfaces")):
                is_micro_eligible = False

        if payload.get("api_change", False) or payload.get("data_model_change", False):
            is_micro_eligible = False

        ee = payload.get("external_effects", {})
        if isinstance(ee, dict):
            if ee.get("external_systems", 0) > 0 or ee.get("user_visible_effects", False) or ee.get("financial_effects", False) or ee.get("security_effects", False):
                is_micro_eligible = False

        if is_micro_eligible:
            return Lane.MICRO

    return Lane.STANDARD


def record_lane_escalation(
    canonical_profile_revision: int,
    prior_lane: str,
    escalated_lane: str,
    reason: str,
    authorized_decision: Optional[str] = None,
) -> EscalationRecord:
    """Stores lane escalation as a canonical profile revision (PD-F4-005)."""
    return EscalationRecord(
        canonical_profile_revision=canonical_profile_revision,
        prior_lane=prior_lane,
        escalated_lane=escalated_lane,
        reason=reason,
        authorized_decision=authorized_decision,
    )


def replay_lane(
    replayed_profile_revision: int,
    escalations: Sequence[EscalationRecord],
    default_lane: Lane = Lane.STANDARD,
) -> Lane:
    """Reproduces escalated lane deterministically on replay (PD-F4-005)."""
    for esc in escalations:
        if esc.canonical_profile_revision == replayed_profile_revision:
            return Lane(esc.escalated_lane)
    return default_lane


def evaluate_f4_lane_selection(
    payload: Mapping[str, Any],
    caller_authority: Optional[str] = None,
    *,
    authority: Optional[str] = None,
    canonical_profile_revision: Optional[int] = None,
) -> GateOutput:
    """Evaluates lane selection gate conformance (PD-F4-001..PD-F4-006)."""
    effective_authority = authority if authority is not None else caller_authority
    if effective_authority != QUALIFIED_EVALUATOR_BOUNDARY:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-F4-001",
            detail="Unauthorized lane evaluation: caller_authority must be QUALIFIED_EVALUATOR",
            failures=["MISSING[PD-F4-001]"],
        )

    if not isinstance(payload, Mapping) or not payload:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-F4-001",
            detail="Invalid or empty payload mapping",
            failures=["MISSING[PD-F4-001]"],
        )

    # 1. Always compute lane deterministically from canonical inputs; compare replay/recorded fields (PD-F4-005).
    try:
        computed = compute_lane(payload)
    except ValueError as exc:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-F4-001",
            detail=f"Invalid depth value during lane computation: {exc}",
            failures=["MISSING[PD-F4-001]"],
        )
    pinned_rev = (
        canonical_profile_revision
        if canonical_profile_revision is not None
        else payload.get("canonical_profile_revision")
    )
    if "replayed_profile_revision" in payload:
        rep_rev = payload.get("replayed_profile_revision")
        if type(rep_rev) is not int or rep_rev <= 0:
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-F4-005",
                detail="replayed_profile_revision must be a positive int",
                failures=["MISSING[PD-F4-005]"],
            )
        if pinned_rev is not None and (type(pinned_rev) is not int or rep_rev != pinned_rev):
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-F4-005",
                detail=f"Replayed profile revision {rep_rev} does not match canonical profile revision {pinned_rev}",
                failures=["MISSING[PD-F4-005]"],
            )
        if "recorded_lane" in payload:
            rec_lane_raw = payload.get("recorded_lane")
            if isinstance(rec_lane_raw, enum.Enum):
                rec_lane_raw = rec_lane_raw.value
            if not isinstance(rec_lane_raw, str) or not rec_lane_raw.strip():
                return GateOutput(
                    state=GateState.MISSING,
                    must_id="PD-F4-005",
                    detail="recorded_lane must be a non-empty lane string",
                    failures=["MISSING[PD-F4-005]"],
                )
            try:
                recorded_lane = Lane(rec_lane_raw.upper())
            except ValueError:
                return GateOutput(
                    state=GateState.MISSING,
                    must_id="PD-F4-005",
                    detail=f"Unknown recorded lane: {rec_lane_raw}",
                    failures=["MISSING[PD-F4-005]"],
                )
            if recorded_lane != computed:
                return GateOutput(
                    state=GateState.MISSING,
                    must_id="PD-F4-005",
                    detail=(
                        f"Recorded lane {recorded_lane.value} contradicts computed canonical lane "
                        f"{computed.value}"
                    ),
                    failures=["MISSING[PD-F4-005]"],
                )

    # 2. Check requested lane vs computed lane (PD-F4-002)
    requested_str = payload.get("requested_lane")
    if not requested_str:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-F4-002",
            detail="requested_lane is missing from payload",
            failures=["MISSING[PD-F4-002]"],
        )

    req_lane_raw = requested_str.value if isinstance(requested_str, enum.Enum) else requested_str
    if not isinstance(req_lane_raw, str) or not req_lane_raw.strip():
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-F4-002",
            detail=f"Unknown requested lane: {requested_str}",
            failures=["MISSING[PD-F4-002]"],
        )
    try:
        requested = Lane(req_lane_raw.strip().upper())
    except ValueError:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-F4-002",
            detail=f"Unknown requested lane: {requested_str}",
            failures=["MISSING[PD-F4-002]"],
        )

    if requested < computed:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-F4-002",
            detail=f"Requested lane {requested.value} is lower than computed lane {computed.value}",
            failures=["MISSING[PD-F4-002]"],
        )

    # 3. Check F1 representation obligation retention (PD-F4-003)
    if payload.get("f1_artifact_class") or payload.get("f1_required_representation"):
        art_class = payload.get("f1_artifact_class")
        req_rep = payload.get("f1_required_representation")
        if req_rep is not None and (type(req_rep) is not str or not req_rep.strip()):
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-F4-003",
                detail=f"Invalid type for key 'f1_required_representation': expected str, got {type(req_rep).__name__}",
                failures=["MISSING[PD-F4-003]"],
            )

        if req_rep == "DDL" and payload.get("ddl_present") is not True:
            f1_res = evaluate_f1_representation(
                {"artifact_class": art_class},
                caller_authority=ARTIFACTS_BOUNDARY,
            )
            return f1_res

    # 4. Check budget exhaustion and budget triple conformance (PD-F4-004)
    if "budget_exhausted" in payload and type(payload["budget_exhausted"]) is not bool:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-F4-004",
            detail=f"Invalid type for boolean key 'budget_exhausted': expected bool, got {type(payload['budget_exhausted']).__name__}",
            failures=["MISSING[PD-F4-004]"],
        )
    if payload.get("budget_exhausted", False):
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-F4-004",
            detail="Budget exhausted during lane evaluation: INCONCLUSIVE",
            failures=["MISSING[PD-F4-004]"],
        )

    # Resolve effective depth and budget triple (PD-F4-004, PD-F4-006)
    try:
        eff_depth, ind_floor = resolve_effective_depth(
            payload.get("profile_derived_depth", payload.get("depth", "D0")),
            payload.get("policy_floor", "D0"),
        )
    except ValueError as exc:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-F4-006",
            detail=f"Invalid depth value: {exc}",
            failures=["MISSING[PD-F4-006]"],
        )
    raw_depth = payload.get("depth", eff_depth if eff_depth != "D0" else "D1")
    try:
        budget = get_depth_budget(raw_depth)
    except ValueError as exc:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-F4-004",
            detail=f"Invalid depth value: {exc}",
            failures=["MISSING[PD-F4-004]"],
        )

    explain: Dict[str, Any] = {
        "computed_lane": computed.value,
        "requested_lane": requested.value,
        "effective_depth": eff_depth,
        "independence_floor": ind_floor,
        "budget_triple": {
            "depth": budget.depth,
            "max_assignments": budget.max_assignments,
            "adapter_resource_limits_class": budget.adapter_resource_limits_class,
            "interruption_budget": budget.interruption_budget,
        },
    }
    if pinned_rev is not None:
        explain["canonical_profile_revision"] = pinned_rev
    if "replayed_profile_revision" in payload:
        explain["replayed_profile_revision"] = payload["replayed_profile_revision"]

    return GateOutput(
        state=GateState.SATISFIED,
        explain=explain,
    )
