"""Shared phase-pack execution helpers (routes strictly through registry.evaluate)."""
from __future__ import annotations

import ast
import pathlib
from dataclasses import dataclass
from typing import Any, Dict, Mapping, Sequence, Set, Tuple

from sclass.product.gate import GateOutput, GateState
from sclass.product.registry import evaluate as registry_evaluate
from sclass.product.registry import evaluate_phase_aggregate_gate


@dataclass(frozen=True)
class PhaseResult:
    phase: str
    state: GateState
    gate_outputs: Tuple[Tuple[str, GateOutput], ...]
    artifacts: Mapping[str, Any]

    def by_must(self) -> Dict[str, GateOutput]:
        return dict(self.gate_outputs)

    def all_satisfied(self) -> bool:
        return self.state is GateState.SATISFIED and all(
            out.state is GateState.SATISFIED for _, out in self.gate_outputs
        )


def evaluate_must(
    must_id: str,
    evidence: Mapping[str, Any] | None,
    *,
    authority: object | None,
) -> GateOutput:
    """Single phase-pack door into Block 2 MUST evaluation."""
    return registry_evaluate(must_id, evidence, authority=authority)


def evaluate_phase_gate(
    phase_key: str,
    evidence: Mapping[str, Any] | None,
    *,
    authority: object | None,
) -> GateOutput:
    """Evaluate a phase aggregate gate through the registry door."""
    return evaluate_phase_aggregate_gate(phase_key, evidence, authority=authority)


def aggregate_phase_state(outputs: Sequence[Tuple[str, GateOutput]]) -> GateState:
    """Fail-closed aggregate: BLOCKED_ON_HUMAN wins over SATISFIED; any MISSING -> MISSING."""
    if not outputs:
        return GateState.MISSING
    if any(out.state is GateState.BLOCKED_ON_HUMAN for _, out in outputs):
        return GateState.BLOCKED_ON_HUMAN
    if any(out.state is not GateState.SATISFIED for _, out in outputs):
        return GateState.MISSING
    return GateState.SATISFIED


def collect_python_symbols(worktree: pathlib.Path, *, rel_paths: Sequence[str] | None = None) -> Set[str]:
    """Extract top-level function/class/constant names from Python files via stdlib ast."""
    root = worktree.resolve()
    symbols: Set[str] = set()
    targets: Sequence[pathlib.Path]
    if rel_paths is not None:
        targets = [root / r for r in rel_paths if str(r).endswith(".py")]
    else:
        targets = sorted(p for p in root.rglob("*.py") if ".git" not in p.parts)
    for fp in targets:
        if not fp.is_file():
            continue
        tree = ast.parse(fp.read_text(encoding="utf-8"), filename=str(fp))
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                symbols.add(node.name)
            elif isinstance(node, ast.Assign):
                for tgt in node.targets:
                    if isinstance(tgt, ast.Name):
                        symbols.add(tgt.id)
    return symbols
