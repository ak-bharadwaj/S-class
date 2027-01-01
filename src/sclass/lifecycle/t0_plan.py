"""Strict loader for the Block 6 T0 PLAN_DECLARATION input file (F1)."""
from __future__ import annotations

import json
import pathlib
from typing import Any

_REQUIRED_STR_KEYS = (
    "plan_id",
    "work_type",
    "lane",
    "risk_tier",
    "depth",
    "task_id",
    "target_rel",
    "test_id",
    "target_symbol",
    "spec_id",
    "p11_proposed_action",
)
_ALLOWED_WORK_TYPES = frozenset({"BUGFIX", "FEATURE", "REFACTOR", "MAINTENANCE", "SECURITY"})
_ALLOWED_LANES = frozenset({"MICRO", "STANDARD", "EXPANDED", "CRITICAL"})
_ALLOWED_RISK_TIERS = frozenset({"LOW", "MEDIUM", "HIGH", "CRITICAL"})
_ALLOWED_DEPTHS = frozenset({"D0", "D1", "D2", "D3", "D4"})
_ALLOWED_PROPOSED_ACTIONS = frozenset({"propose_p0_reentry", "p0_reentry"})
_REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
DEFAULT_T0_PLAN_PATH = _REPO_ROOT / "product" / "t0_plan.json"


def _require_nonempty_str(obj: dict[str, Any], key: str) -> str:
    val = obj.get(key)
    if type(val) is not str or not val.strip():
        raise ValueError(f"T0 plan field {key!r} must be a non-empty exact str")
    return val


def _require_str_list(obj: dict[str, Any], key: str) -> list[str]:
    val = obj.get(key)
    if not isinstance(val, list) or not val or any(type(x) is not str or not x.strip() for x in val):
        raise ValueError(f"T0 plan field {key!r} must be a non-empty list of non-empty exact str")
    return list(val)


def load_t0_plan(plan_path: pathlib.Path | str | None = None) -> dict[str, Any]:
    """Load and strictly validate a T0 plan JSON file; never supplies fallback defaults."""
    path = DEFAULT_T0_PLAN_PATH if plan_path is None else pathlib.Path(plan_path)
    if not path.is_file():
        raise ValueError(f"T0 plan file not found: {path}")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"T0 plan file unreadable or malformed JSON: {exc}") from exc
    if not isinstance(raw, dict):
        raise ValueError("T0 plan JSON root must be an object")

    out: dict[str, Any] = {}
    for key in _REQUIRED_STR_KEYS:
        out[key] = _require_nonempty_str(raw, key)
    if out["work_type"] not in _ALLOWED_WORK_TYPES:
        raise ValueError(f"T0 plan work_type invalid: {out['work_type']!r}")
    if out["lane"] not in _ALLOWED_LANES:
        raise ValueError(f"T0 plan lane invalid: {out['lane']!r}")
    if out["risk_tier"] not in _ALLOWED_RISK_TIERS:
        raise ValueError(f"T0 plan risk_tier invalid: {out['risk_tier']!r}")
    if out["depth"] not in _ALLOWED_DEPTHS:
        raise ValueError(f"T0 plan depth invalid: {out['depth']!r}")
    if out["p11_proposed_action"] not in _ALLOWED_PROPOSED_ACTIONS:
        raise ValueError(f"T0 plan p11_proposed_action invalid: {out['p11_proposed_action']!r}")

    out["requirement_ids"] = _require_str_list(raw, "requirement_ids")
    out["p3_must_ids"] = _require_str_list(raw, "p3_must_ids")

    raw_tasks = raw.get("tasks")
    if not isinstance(raw_tasks, list) or not raw_tasks:
        raise ValueError("T0 plan field 'tasks' must be a non-empty list")
    tasks: list[dict[str, Any]] = []
    for entry in raw_tasks:
        if not isinstance(entry, dict):
            raise ValueError("Each T0 plan task entry must be an object")
        tid = _require_nonempty_str(entry, "task_id")
        units = entry.get("units")
        if type(units) is not int or units < 1:
            raise ValueError(f"T0 plan task {tid!r} units must be a positive exact int")
        ws = entry.get("declared_write_set")
        if ws is None:
            ws_norm: list[str] | None = None
        elif isinstance(ws, list) and all(type(p) is str and p.strip() for p in ws):
            ws_norm = list(ws)
        else:
            raise ValueError(f"T0 plan task {tid!r} declared_write_set must be list[str] or null")
        tasks.append({"task_id": tid, "units": units, "declared_write_set": ws_norm})
    out["tasks"] = tasks
    raw_packs = raw.get("selected_packs")
    if raw_packs is None:
        out["selected_packs"] = []
    elif isinstance(raw_packs, list) and all(type(x) is str and x.strip() for x in raw_packs):
        out["selected_packs"] = list(raw_packs)
    else:
        raise ValueError("T0 plan field 'selected_packs' must be list[str]")
    raw_ovs = raw.get("overlay_refs")
    if raw_ovs is None:
        out["overlay_refs"] = []
    elif isinstance(raw_ovs, list) and all(type(x) is str and x.strip() for x in raw_ovs):
        out["overlay_refs"] = list(raw_ovs)
    else:
        raise ValueError("T0 plan field 'overlay_refs' must be list[str]")
    return out
