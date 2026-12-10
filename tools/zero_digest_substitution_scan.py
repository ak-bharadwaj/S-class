#!/usr/bin/env python3
"""M2 Permanent Class-Wide Zero-Digest & Type-Confused Digest Substitution Scan.

Reuses tools/omission_matrix.py `load_all_happy_inputs()` across all active 195 MUSTs,
recursively locates every digest-shaped string (`sha256:`+64hex or bare 64hex) at any depth
including inside lists/tuples/dicts, substitutes one occurrence at a time with:
  1. Matching-format zero digest (`sha256:`+'0'*64 or bare '0'*64)
  2. Type-confused / malformed digests (`0`, `b""`, `None`, `"sha256:" + "a"*63`, uppercase `"sha256:" + "A"*64`)
and asserts `evaluate(...)` never returns `GateState.SATISFIED` unless explicitly listed
with an independence-verified non-decision-bearing entry in `product/ZERO-DIGEST-EXEMPTIONS.csv`.
"""
from __future__ import annotations

import copy
import csv
import pathlib
import re
import sys
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
for _d in (REPO_ROOT, REPO_ROOT / "src", REPO_ROOT / "tools", REPO_ROOT / "tests/block2"):
    if str(_d) not in sys.path:
        sys.path.insert(0, str(_d))

from omission_matrix import load_all_happy_inputs  # noqa: E402
from sclass.product.gate import GateOutput, GateState  # noqa: E402
from sclass.product.registry import evaluate  # noqa: E402
from sclass.product.registry_table import REGISTRY_TABLE_ROWS  # noqa: E402
from tests.helpers.qualification_helpers import (  # noqa: E402
    attach_test_adapter_ref,
    test_only_registry_authority,
    use_test_only_qualified_registry,
)

DIGEST_SHAPED_RE = re.compile(r"^(?:sha256:)?[0-9a-fA-F]{64}$")
ZERO_PREFIXED = "sha256:" + "0" * 64
ZERO_BARE = "0" * 64
EXEMPTIONS_PATH = REPO_ROOT / "product" / "ZERO-DIGEST-EXEMPTIONS.csv"

TYPE_CONFUSED_VARIANTS: Tuple[Tuple[str, Any], ...] = (
    ("int_0", 0),
    ("bytes_empty", b""),
    ("none", None),
    ("sha256_63hex", "sha256:" + "a" * 63),
    ("uppercase_hex", "sha256:" + "A" * 64),
)


def find_digest_paths(obj: Any, path: str = "") -> List[Tuple[str, str]]:
    """Return sorted (path, orig_value) for every digest-shaped string at any depth."""
    hits: List[Tuple[str, str]] = []
    if type(obj) is str and DIGEST_SHAPED_RE.match(obj):
        hits.append((path, obj))
    elif isinstance(obj, Mapping):
        for k in sorted(obj.keys(), key=str):
            sub_path = f"{path}.{k}" if path else str(k)
            hits.extend(find_digest_paths(obj[k], sub_path))
    elif isinstance(obj, (list, tuple)):
        for idx, item in enumerate(obj):
            hits.extend(find_digest_paths(item, f"{path}[{idx}]"))
    return hits


def _set_by_tokens(node: Any, tokens: List[str], value: Any) -> Any:
    if not tokens:
        return value
    tok = tokens[0]
    rest = tokens[1:]
    if tok.startswith("["):
        idx = int(tok[1:-1])
        items = list(node)
        items[idx] = _set_by_tokens(items[idx], rest, value)
        return tuple(items) if isinstance(node, tuple) else items
    out = dict(node)
    out[tok] = _set_by_tokens(out[tok], rest, value)
    return out


def set_value_at_path(obj: Any, path: str, value: Any) -> Any:
    """Return a deep copy of `obj` with the single occurrence at `path` replaced."""
    root = copy.deepcopy(obj)
    tokens = re.findall(r"[^.\[\]]+|\[\d+\]", path)
    return _set_by_tokens(root, tokens, value)


def load_zero_digest_exemptions(
    exemptions_path: pathlib.Path = EXEMPTIONS_PATH,
) -> Dict[Tuple[str, str], str]:
    """Load committed (must_id, path) -> reason exemptions from CSV."""
    if not exemptions_path.is_file():
        return {}
    out: Dict[Tuple[str, str], str] = {}
    with exemptions_path.open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            mid = (row.get("must_id") or "").strip()
            path = (row.get("path") or "").strip()
            reason = (row.get("reason") or "").strip()
            if mid and path:
                out[(mid, path)] = reason
    return out


def run_zero_digest_substitution_scan(
    *,
    happy_inputs: Optional[Mapping[str, Mapping[str, Any]]] = None,
    evaluator_fn: Optional[Callable[..., GateOutput]] = None,
    exemptions: Optional[Mapping[Tuple[str, str], str]] = None,
) -> Dict[str, Any]:
    """Run zero-digest & type-confused substitution across all happy MUST inputs."""
    all_happy = dict(happy_inputs) if happy_inputs is not None else load_all_happy_inputs()
    eval_callable = evaluator_fn if evaluator_fn is not None else evaluate
    ex_map = dict(exemptions) if exemptions is not None else load_zero_digest_exemptions()
    rows_by_id = {r["must_id"]: r for r in REGISTRY_TABLE_ROWS}
    auth = test_only_registry_authority()

    musts_with_digests = 0
    substitutions = 0
    rejected = 0
    exempt_hits = 0
    accepted: List[Dict[str, Any]] = []
    type_confused_subs = 0
    type_confused_rejected = 0
    type_confused_exempt = 0
    type_confused_accepted: List[Dict[str, Any]] = []
    variant_accepted_counts: Dict[str, int] = {name: 0 for name, _ in TYPE_CONFUSED_VARIANTS}

    with use_test_only_qualified_registry():
        for mid, raw_ev in sorted(all_happy.items()):
            row = rows_by_id.get(mid, {"needs_engine": False})
            base_ev = copy.deepcopy(
                attach_test_adapter_ref(mid, raw_ev, needs_engine=bool(row.get("needs_engine")))
            )
            base_out = eval_callable(mid, base_ev, authority=auth)
            if base_out.state != GateState.SATISFIED:
                raise RuntimeError(
                    f"Happy input for {mid} unexpectedly returned {base_out.state} ({base_out.detail})"
                )

            digest_paths = find_digest_paths(base_ev)
            if not digest_paths:
                continue
            musts_with_digests += 1

            for path, orig_val in digest_paths:
                substitutions += 1
                zero_val = ZERO_PREFIXED if orig_val.startswith("sha256:") else ZERO_BARE
                mut_ev = set_value_at_path(base_ev, path, zero_val)
                out = eval_callable(mid, mut_ev, authority=auth)
                if (mid, path) in ex_map:
                    exempt_hits += 1
                elif out.state == GateState.SATISFIED:
                    accepted.append(
                        {"must_id": mid, "path": path, "orig": orig_val, "substituted": zero_val}
                    )
                else:
                    rejected += 1

                for var_name, var_val in TYPE_CONFUSED_VARIANTS:
                    type_confused_subs += 1
                    mut_tc = set_value_at_path(base_ev, path, var_val)
                    out_tc = eval_callable(mid, mut_tc, authority=auth)
                    if (mid, path) in ex_map:
                        type_confused_exempt += 1
                    elif out_tc.state == GateState.SATISFIED:
                        variant_accepted_counts[var_name] += 1
                        type_confused_accepted.append(
                            {
                                "must_id": mid,
                                "path": path,
                                "variant": var_name,
                                "orig": orig_val,
                            }
                        )
                    else:
                        type_confused_rejected += 1

    return {
        "musts_total_happy": len(all_happy),
        "musts_scanned_with_digests": musts_with_digests,
        "substitutions": substitutions,
        "rejected": rejected,
        "exempt": exempt_hits,
        "accepted_count": len(accepted),
        "accepted": accepted,
        "type_confused_substitutions": type_confused_subs,
        "type_confused_rejected": type_confused_rejected,
        "type_confused_exempt": type_confused_exempt,
        "type_confused_accepted_count": len(type_confused_accepted),
        "type_confused_accepted": type_confused_accepted,
        "variant_accepted_counts": variant_accepted_counts,
        "ok": len(accepted) == 0 and len(type_confused_accepted) == 0,
    }


def main() -> int:
    res = run_zero_digest_substitution_scan()
    print("=== M2 ZERO-DIGEST SUBSTITUTION SCAN ===")
    print(f"MUSTS_HAPPY={res['musts_total_happy']} MUSTS_SCANNED={res['musts_scanned_with_digests']}")
    print(
        f"ZERO_SUBS={res['substitutions']} REJECTED={res['rejected']} "
        f"EXEMPT={res['exempt']} ACCEPTED={res['accepted_count']}"
    )
    print(
        f"TYPE_CONFUSED_SUBS={res['type_confused_substitutions']} "
        f"REJECTED={res['type_confused_rejected']} "
        f"EXEMPT={res['type_confused_exempt']} "
        f"ACCEPTED={res['type_confused_accepted_count']} "
        f"BY_VARIANT={res['variant_accepted_counts']}"
    )
    if res["accepted"]:
        for item in res["accepted"]:
            print(f"  FAIL_ZERO_ACCEPT: {item}")
    if res["type_confused_accepted"]:
        for item in res["type_confused_accepted"]:
            print(f"  FAIL_TYPE_ACCEPT: {item}")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
