"""Authoritative Lifecycle P1 & P4 Engine for S-Class Product Layer.

Implements normative requirements for Chapter 2 Discovery (P1) & Decomposition (P4):
- PD-CH2-056: P1 MUST classify unresolvable target snapshot, incomplete index coverage, or missing unknown outcome as MISSING.
- PD-CH2-057: P1 MUST resolve required skills/depth against policy/profile precedence and pin their digests into context/step-pack.
- PD-CH2-029: P4 MUST enforce task-count and task-unit caps from the F4 lane's canonical Policy defaults.
- PD-CH2-031: WorkGraph dependency edges MUST be acyclic.
- PD-CH2-032: Known write-set overlap MUST serialize mechanically; unknown/undeclared write sets MUST block for human resolution.
"""
from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional, Sequence, Set, Tuple

from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY, is_nonzero_canonical_digest
from sclass.product.gate import GateOutput, GateState, require_bool_field, require_sequence_field


def _is_valid_digest_or_opaque(val: Any) -> bool:
    if type(val) is not str or not val.strip():
        return False
    if val.startswith("sha256:"):
        return is_nonzero_canonical_digest(val)
    return True

# Master P4 lane defaults (L1894, L1921, AppF L10165-10167)
DEFAULT_POLICY_CAPS: Dict[str, Dict[str, int]] = {
    "MICRO": {"max_task_count": 4, "max_task_units": 4, "max_total_units": 8},
    "STANDARD": {"max_task_count": 16, "max_task_units": 12, "max_total_units": 64},
    "CRITICAL": {"max_task_count": 64, "max_task_units": 32, "max_total_units": 512},
}

# Master P1 discovery completeness floor (L1685-1695, AppF L10820-10855)
PINNED_MIN_INDEX_COVERAGE: float = 1.0

__all__ = [
    "QUALIFIED_EVALUATOR_BOUNDARY",
    "DEFAULT_POLICY_CAPS",
    "PINNED_MIN_INDEX_COVERAGE",
    "evaluate_pd_ch2_056_discovery_completeness",
    "evaluate_pd_ch2_057_skill_depth_precedence",
    "evaluate_pd_ch2_029_task_caps",
    "evaluate_pd_ch2_031_work_graph_acyclic",
    "evaluate_pd_ch2_032_write_set_overlap",
    "evaluate_p1_p4_gate",
]


def evaluate_pd_ch2_056_discovery_completeness(
    target_snapshot_resolved: bool,
    index_coverage_ratio: float,
    high_impact_unknowns_resolved: bool,
    min_index_coverage: float = 1.0,
    target_snapshot_digest: Optional[str] = None,
    policy_digest: Optional[str] = None,
    evaluator_record_ref: Optional[str] = None,
    *,
    authority: Optional[str] = None,
) -> GateOutput:
    """PD-CH2-056 (Master L1685-1695, AppF L10820-10855): P1 discovery completeness classification."""
    if authority != QUALIFIED_EVALUATOR_BOUNDARY:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-056",
            detail="Caller lacks qualified evaluator authority",
        )

    if (
        type(target_snapshot_resolved) is not bool
        or type(index_coverage_ratio) is bool
        or not isinstance(index_coverage_ratio, (int, float))
        or type(high_impact_unknowns_resolved) is not bool
        or type(min_index_coverage) is bool
        or not isinstance(min_index_coverage, (int, float))
    ):
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-056",
            detail="Arguments must be exact bool/float types",
        )

    for label, val in (
        ("target_snapshot_digest", target_snapshot_digest),
        ("policy_digest", policy_digest),
    ):
        if not _is_valid_digest_or_opaque(val):
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH2-056",
                detail=f"{label} must be a non-empty string",
            )
    if type(evaluator_record_ref) is not str or not evaluator_record_ref.strip():
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-056",
            detail="evaluator_record_ref must be a non-empty string",
        )

    if not target_snapshot_resolved:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-056",
            detail="Unresolvable target snapshot classified as MISSING",
        )

    if min_index_coverage < PINNED_MIN_INDEX_COVERAGE or min_index_coverage > 1.0:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-056",
            detail=f"Caller min_index_coverage {min_index_coverage} violates pinned policy floor {PINNED_MIN_INDEX_COVERAGE}",
        )

    if index_coverage_ratio < min_index_coverage:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-056",
            detail=f"Incomplete index coverage ({index_coverage_ratio} < {min_index_coverage}) classified as MISSING",
        )

    if not high_impact_unknowns_resolved:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-056",
            detail="Missing high-impact unknown outcome classified as MISSING",
        )

    return GateOutput(
        state=GateState.SATISFIED,
        detail="P1 target snapshot, index coverage, and unknowns completely resolved",
    )


def evaluate_pd_ch2_057_skill_depth_precedence(
    skills_resolved: bool,
    pinned_skill_digests: Sequence[str] | Mapping[str, str],
    policy_floor_respected: bool,
    profile_digest: Optional[str] = None,
    policy_floor_digest: Optional[str] = None,
    *,
    authority: Optional[str] = None,
) -> GateOutput:
    """PD-CH2-057 (Master L1685-1695, AppF L10870-10895): P1 skill/depth precedence and digest pinning."""
    if authority != QUALIFIED_EVALUATOR_BOUNDARY:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-057",
            detail="Caller lacks qualified evaluator authority",
        )

    if err := (
        require_bool_field("PD-CH2-057", "skills_resolved", skills_resolved)
        or require_bool_field("PD-CH2-057", "policy_floor_respected", policy_floor_respected)
    ):
        return err

    for label, val in (
        ("profile_digest", profile_digest),
        ("policy_floor_digest", policy_floor_digest),
    ):
        if not _is_valid_digest_or_opaque(val):
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH2-057",
                detail=f"{label} must be a non-empty string",
            )

    if (
        not isinstance(pinned_skill_digests, (Sequence, Mapping))
        or isinstance(pinned_skill_digests, (str, bytes))
    ):
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-057",
            detail=f"Invalid type for key 'pinned_skill_digests': expected Sequence/Mapping, got {type(pinned_skill_digests).__name__}",
        )

    digest_items = pinned_skill_digests.values() if isinstance(pinned_skill_digests, Mapping) else pinned_skill_digests
    if any(not _is_valid_digest_or_opaque(d) for d in digest_items):
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-057",
            detail="Each pinned_skill_digests entry must be a non-empty string",
        )

    if not skills_resolved or not pinned_skill_digests or not policy_floor_respected:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-057",
            detail="Required skills, pinned digests, or policy depth floors missing",
        )

    return GateOutput(
        state=GateState.SATISFIED,
        detail="Skills resolved against policy precedence and pinned into context/step-pack",
    )


def evaluate_pd_ch2_029_task_caps(
    lane_type: str,
    task_units: int,
    task_count: int = 1,
    total_units: Optional[int] = None,
    *,
    custom_caps: Optional[Mapping[str, Mapping[str, int]]] = None,
    authority: Optional[str] = None,
) -> GateOutput:
    """PD-CH2-029 (Master L1894, L1921, AppF L10165-10167): P4 task-count, unit, and total-unit caps."""
    if authority != QUALIFIED_EVALUATOR_BOUNDARY:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-029",
            detail="Caller lacks qualified evaluator authority",
        )

    if type(lane_type) is not str or type(task_units) is not int or type(task_count) is not int:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-029",
            detail="lane_type must be str and task_units/task_count must be exact ints",
        )

    if total_units is not None and (type(total_units) is not int or total_units <= 0 or total_units < task_units):
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-029",
            detail="total_units must be an exact positive int >= task_units when provided",
        )

    if custom_caps is not None:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-029",
            detail="Caller custom_caps override is forbidden; caps must come from pinned DEFAULT_POLICY_CAPS",
        )

    if task_units <= 0 or task_count <= 0:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-029",
            detail=f"task_units ({task_units}) and task_count ({task_count}) must be positive integers",
        )

    caps = DEFAULT_POLICY_CAPS
    if lane_type.upper() not in caps:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-029",
            detail=f"Unknown lane type: {lane_type}",
        )
    lane_caps = caps[lane_type.upper()]

    max_units = lane_caps["max_task_units"]
    max_count = lane_caps["max_task_count"]
    max_total = lane_caps["max_total_units"]
    effective_total = total_units if total_units is not None else task_units * task_count

    if task_units > max_units:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-029",
            detail=f"{lane_type} task of {task_units} units exceeds {max_units}-unit cap",
        )

    if task_count > max_count:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-029",
            detail=f"{lane_type} task count of {task_count} exceeds {max_count} cap",
        )

    if effective_total > max_total:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-029",
            detail=f"{lane_type} total units {effective_total} exceeds {max_total}-unit total cap",
        )

    return GateOutput(
        state=GateState.SATISFIED,
        detail=f"{lane_type} tasks within policy caps ({task_units}<={max_units}, {task_count}<={max_count}, {effective_total}<={max_total})",
    )


def evaluate_pd_ch2_031_work_graph_acyclic(
    graph_edges: Mapping[str, Sequence[str]],
    *,
    authority: Optional[str] = None,
) -> GateOutput:
    """PD-CH2-031 (Master L1922): WorkGraph dependency edges MUST be acyclic."""
    if authority != QUALIFIED_EVALUATOR_BOUNDARY:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-031",
            detail="Caller lacks qualified evaluator authority",
        )

    if not isinstance(graph_edges, Mapping):
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-031",
            detail="graph_edges must be a mapping",
        )

    for src, neighbors in graph_edges.items():
        if type(src) is not str or not src.strip():
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH2-031",
                detail="graph_edges keys must be non-empty strings",
            )
        if not isinstance(neighbors, (list, tuple, set, frozenset)):
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH2-031",
                detail=f"Neighbors for {src} must be a sequence/set, not {type(neighbors).__name__}",
            )
        if any(type(n) is not str or not n.strip() for n in neighbors):
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH2-031",
                detail=f"Neighbors for {src} must be non-empty strings",
            )

    # Detect cycles using DFS cycle detection
    visited: Dict[str, int] = {}  # 0: unvisited, 1: visiting, 2: visited

    def has_cycle(node: str) -> bool:
        visited[node] = 1
        for neighbor in graph_edges.get(node, []):
            state = visited.get(neighbor, 0)
            if state == 1:
                return True
            if state == 0 and has_cycle(neighbor):
                return True
        visited[node] = 2
        return False

    all_nodes = set(graph_edges.keys())
    for targets in graph_edges.values():
        all_nodes.update(targets)

    for node in sorted(all_nodes):
        if visited.get(node, 0) == 0:
            if has_cycle(node):
                return GateOutput(
                    state=GateState.MISSING,
                    must_id="PD-CH2-031",
                    detail=f"WorkGraph dependency cycle detected involving {node}",
                )

    return GateOutput(
        state=GateState.SATISFIED,
        detail="WorkGraph dependency graph is strictly acyclic",
    )


def evaluate_pd_ch2_032_write_set_overlap(
    tasks: Sequence[Mapping[str, Any]],
    *,
    authority: Optional[str] = None,
) -> GateOutput:
    """PD-CH2-032: Known write-set overlap MUST serialize mechanically; unknown write sets block for human."""
    if authority != QUALIFIED_EVALUATOR_BOUNDARY:
        return GateOutput(
            state=GateState.BLOCKED_ON_HUMAN,
            must_id="PD-CH2-032",
            detail="Caller lacks qualified evaluator authority",
        )

    if err := require_sequence_field("PD-CH2-032", "tasks", tasks, allow_empty=False):
        return err

    for task in tasks:
        if not isinstance(task, Mapping):
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH2-032",
                detail="Each task entry must be a mapping",
            )
        ws = task.get("declared_write_set")
        if ws is None:
            return GateOutput(
                state=GateState.BLOCKED_ON_HUMAN,
                must_id="PD-CH2-032",
                detail=f"Task {task.get('task_id', 'unknown')} has unknown/undeclared write set",
            )
        if not isinstance(ws, (list, tuple, set, frozenset)) or any(type(p) is not str or not p.strip() for p in ws):
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH2-032",
                detail=f"Task {task.get('task_id', 'unknown')} declared_write_set must be a collection of non-empty strings",
            )

    # Known write sets: check overlap between parallel tasks
    overlap_detected = False
    seen_writes: Set[str] = set()
    for task in tasks:
        ws = set(task["declared_write_set"])
        if seen_writes.intersection(ws):
            overlap_detected = True
        seen_writes.update(ws)

    if overlap_detected:
        all_serialized = all(task.get("serialized") is True for task in tasks)
        if not all_serialized:
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH2-032",
                detail="Known write-set overlap detected but tasks are not mechanically serialized",
            )
        return GateOutput(
            state=GateState.SATISFIED,
            must_id="PD-CH2-032",
            detail="Known overlap detected and mechanically serialized",
        )

    return GateOutput(
        state=GateState.SATISFIED,
        detail="Write sets inspected: no unhandled overlaps or unknown write sets",
    )


def evaluate_p1_p4_gate(
    manifest: Mapping[str, Any],
    *,
    authority: Optional[str] = None,
) -> GateOutput:
    """Composite gate evaluator for Lifecycle P1 and P4 obligations."""
    if authority != QUALIFIED_EVALUATOR_BOUNDARY:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-056",
            detail="Caller lacks qualified evaluator authority",
            failures=[
                "MISSING[PD-CH2-056]", "MISSING[PD-CH2-057]", "MISSING[PD-CH2-029]",
                "MISSING[PD-CH2-031]", "BLOCKED_ON_HUMAN[PD-CH2-032]",
            ],
        )

    if not isinstance(manifest, Mapping) or not manifest:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-056",
            detail="Manifest is empty or missing required fields",
        )

    # 1. PD-CH2-056
    r056 = evaluate_pd_ch2_056_discovery_completeness(
        target_snapshot_resolved=manifest.get("target_snapshot_resolved"),
        index_coverage_ratio=manifest.get("index_coverage_ratio"),
        high_impact_unknowns_resolved=manifest.get("high_impact_unknowns_resolved"),
        target_snapshot_digest=manifest.get("target_snapshot_digest"),
        policy_digest=manifest.get("policy_digest"),
        evaluator_record_ref=manifest.get("evaluator_record_ref"),
        authority=authority,
    )
    if r056.state != GateState.SATISFIED:
        return r056

    # 2. PD-CH2-057
    r057 = evaluate_pd_ch2_057_skill_depth_precedence(
        skills_resolved=manifest.get("skills_resolved"),
        pinned_skill_digests=manifest.get("pinned_skill_digests"),
        policy_floor_respected=manifest.get("policy_floor_respected"),
        profile_digest=manifest.get("profile_digest"),
        policy_floor_digest=manifest.get("policy_floor_digest"),
        authority=authority,
    )
    if r057.state != GateState.SATISFIED:
        return r057

    # 3. PD-CH2-029
    r029 = evaluate_pd_ch2_029_task_caps(
        lane_type=manifest.get("lane_type"),
        task_units=manifest.get("task_units"),
        task_count=manifest.get("task_count"),
        authority=authority,
    )
    if r029.state != GateState.SATISFIED:
        return r029

    # 4. PD-CH2-031
    r031 = evaluate_pd_ch2_031_work_graph_acyclic(
        graph_edges=manifest.get("graph_edges"),
        authority=authority,
    )
    if r031.state != GateState.SATISFIED:
        return r031

    # 5. PD-CH2-032
    r032 = evaluate_pd_ch2_032_write_set_overlap(
        tasks=manifest.get("tasks"),
        authority=authority,
    )
    if r032.state != GateState.SATISFIED:
        return r032

    return GateOutput(
        state=GateState.SATISFIED,
        detail="All P1 and P4 lifecycle obligations satisfied",
    )
