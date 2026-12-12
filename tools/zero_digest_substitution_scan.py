#!/usr/bin/env python3
"""M2/N2 Permanent Class-Wide Zero-Digest, Key-Name Union & Type-Confused Substitution Scan.

Reuses tools/omission_matrix.py `load_all_happy_inputs()` across all active 195 MUSTs,
discovers candidate digest fields via BOTH:
  - Shape-based discovery (`sha256:`+64hex or bare 64hex at any depth, incl. inside lists/tuples/dicts)
  - Key-name discovery (`digest|hash|sha256|checksum|fingerprint`, case-insensitive)
Takes the UNION and substitutes one occurrence at a time with:
  1. Shape-matched zero digest (`zero_like`) and `zero-in-list` for list/tuple fields
  2. Type-confused / malformed digests (`0`, `b""`, `None`, `"sha256:" + "a"*63`, uppercase `"sha256:" + "A"*64`)
  3. `""` and `None` (only permitted on verified `inert-and-correct` keys; any non-inert acceptance fails)
"""
from __future__ import annotations

import copy
import csv
import pathlib
import re
import sys
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Set, Tuple

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
for _d in (REPO_ROOT, REPO_ROOT / "src", REPO_ROOT / "tools", REPO_ROOT / "tests/block2"):
    if str(_d) not in sys.path:
        sys.path.insert(0, str(_d))

from omission_matrix import load_all_happy_inputs, run_omission_matrix  # noqa: E402
from sclass.product.gate import GateOutput, GateState  # noqa: E402
from sclass.product.registry import evaluate  # noqa: E402
from sclass.product.registry_table import REGISTRY_TABLE_ROWS  # noqa: E402
from tests.helpers.qualification_helpers import (  # noqa: E402
    attach_test_adapter_ref,
    test_only_registry_authority,
    use_test_only_qualified_registry,
)

DIGEST_SHAPED_RE = re.compile(r"^(?:sha256:)?[0-9a-fA-F]{64}$")
KEY_NAME_DIGEST_RE = re.compile(r"(digest|hash|sha256|checksum|fingerprint)", re.I)
CANONICAL_LOWER_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
ZERO_PREFIXED = "sha256:" + "0" * 64
ZERO_BARE = "0" * 64
EXEMPTIONS_PATH = REPO_ROOT / "product" / "ZERO-DIGEST-EXEMPTIONS.csv"

class _ZeroStrSubclass(str):
    """str subclass used to verify isinstance(..., str) zero-digest checks."""


TYPE_CONFUSED_VARIANTS: Tuple[Tuple[str, Any], ...] = (
    ("int_0", 0),
    ("bytes_empty", b""),
    ("none", None),
    ("sha256_63hex", "sha256:" + "a" * 63),
    ("uppercase_hex", "sha256:" + "A" * 64),
    ("bytes_zero32", b"\x00" * 32),
    ("bytearray_zero32", bytearray(32)),
    ("bytes_ascii_zero64", b"0" * 64),
    ("bytes_sha256_zero64", b"sha256:" + b"0" * 64),
    ("str_subclass_zero", _ZeroStrSubclass(ZERO_PREFIXED)),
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


def find_shape_path_tuples(obj: Any, p: Tuple[Any, ...] = ()) -> List[Tuple[Tuple[Any, ...], Any]]:
    """Return (path_tuple, val) for every digest-shaped string at any depth."""
    hits: List[Tuple[Tuple[Any, ...], Any]] = []
    if type(obj) is str and DIGEST_SHAPED_RE.match(obj):
        hits.append((p, obj))
    elif isinstance(obj, Mapping):
        for k in sorted(obj.keys(), key=str):
            hits.extend(find_shape_path_tuples(obj[k], p + (k,)))
    elif isinstance(obj, (list, tuple)):
        for idx, item in enumerate(obj):
            hits.extend(find_shape_path_tuples(item, p + (idx,)))
    return hits


def find_keyname_path_tuples(obj: Any, p: Tuple[Any, ...] = ()) -> List[Tuple[Tuple[Any, ...], Any]]:
    """Return (path_tuple, val) for every dict key whose name matches digest|hash|sha256|checksum|fingerprint."""
    hits: List[Tuple[Tuple[Any, ...], Any]] = []
    if isinstance(obj, Mapping):
        for k, v in obj.items():
            sub_p = p + (k,)
            if KEY_NAME_DIGEST_RE.search(str(k)) and isinstance(v, (str, list, tuple, dict)):
                hits.append((sub_p, v))
            hits.extend(find_keyname_path_tuples(v, sub_p))
    elif isinstance(obj, (list, tuple)):
        for idx, item in enumerate(obj):
            hits.extend(find_keyname_path_tuples(item, p + (idx,)))
    return hits


def set_value_by_tuple(obj: Any, path_tuple: Tuple[Any, ...], value: Any) -> Any:
    """Return a deep copy of `obj` with `path_tuple` replaced, preserving tuples if encountered."""
    if not path_tuple:
        return value
    k = path_tuple[0]
    rest = path_tuple[1:]
    if isinstance(obj, tuple):
        items = list(obj)
        items[k] = set_value_by_tuple(items[k], rest, value)
        return tuple(items)
    if isinstance(obj, list):
        items = list(obj)
        items[k] = set_value_by_tuple(items[k], rest, value)
        return items
    out = dict(copy.deepcopy(obj))
    out[k] = set_value_by_tuple(out[k], rest, value)
    return out


def zero_like_value(v: Any) -> Any:
    """Return a matching-container-shape zero digest matching CL reference scan semantics."""
    if isinstance(v, str):
        return (
            ZERO_PREFIXED
            if v.startswith("sha256:") or not CANONICAL_LOWER_HEX64_RE.fullmatch(v)
            else ZERO_BARE
        )
    if isinstance(v, list):
        return [zero_like_value(x) for x in v] if v else [ZERO_PREFIXED]
    if isinstance(v, tuple):
        return tuple(zero_like_value(x) for x in v) if v else (ZERO_PREFIXED,)
    if isinstance(v, dict):
        return {k: zero_like_value(x) for k, x in v.items()} if v else {"k": ZERO_PREFIXED}
    return ZERO_PREFIXED


def _format_dot_path(path_tuple: Tuple[Any, ...]) -> str:
    return ".".join(str(x) for x in path_tuple)


def _format_bracket_path(path_tuple: Tuple[Any, ...]) -> str:
    out = ""
    for part in path_tuple:
        if isinstance(part, int):
            out += f"[{part}]"
        else:
            out = f"{out}.{part}" if out else str(part)
    return out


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


def _is_exempt(
    must_id: str,
    path_tuple: Tuple[Any, ...],
    ex_map: Mapping[Tuple[str, str], str],
) -> bool:
    return (must_id, _format_dot_path(path_tuple)) in ex_map or (
        must_id,
        _format_bracket_path(path_tuple),
    ) in ex_map


def run_zero_digest_substitution_scan(
    *,
    happy_inputs: Optional[Mapping[str, Mapping[str, Any]]] = None,
    evaluator_fn: Optional[Callable[..., GateOutput]] = None,
    exemptions: Optional[Mapping[Tuple[str, str], str]] = None,
    inert_keys: Optional[Iterable[Tuple[str, str]]] = None,
) -> Dict[str, Any]:
    """Run shape + key-name union zero-digest & type-confused substitution across happy MUST inputs."""
    all_happy = dict(happy_inputs) if happy_inputs is not None else load_all_happy_inputs()
    eval_callable = evaluator_fn if evaluator_fn is not None else evaluate
    ex_map = dict(exemptions) if exemptions is not None else load_zero_digest_exemptions()
    if inert_keys is None:
        _, _, _, _, _, inert_rows = run_omission_matrix()
        inert_set: Set[Tuple[str, str]] = {(m, k) for m, k, _ in inert_rows}
    else:
        inert_set = {(m, k) for m, k in inert_keys}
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

    keyname_musts: Set[str] = set()
    keyname_fields = 0
    union_musts: Set[str] = set()
    union_fields = 0
    union_zero_subs = 0
    union_zero_rejected = 0
    union_zero_exempt = 0
    union_zero_accepted: List[Dict[str, Any]] = []
    zero_in_list_subs = 0
    zero_in_list_rejected = 0
    zero_in_list_exempt = 0
    zero_in_list_accepted: List[Dict[str, Any]] = []
    empty_or_none_accepted: List[Dict[str, Any]] = []
    unjustified_empty_or_none_accepted: List[Dict[str, Any]] = []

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
            if digest_paths:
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

            kn_list = find_keyname_path_tuples(base_ev)
            sh_list = find_shape_path_tuples(base_ev)
            if kn_list:
                keyname_musts.add(mid)
            keyname_fields += len(kn_list)

            kn_map = {pt: val for pt, val in kn_list}
            sh_map = {pt: val for pt, val in sh_list}
            union_ordered: List[Tuple[Tuple[Any, ...], Any, bool, bool]] = []
            seen_pts: Set[Tuple[Any, ...]] = set()
            for pt, val in kn_list + sh_list:
                if pt not in seen_pts:
                    seen_pts.add(pt)
                    union_ordered.append((pt, val, pt in kn_map, pt in sh_map))
            if union_ordered:
                union_musts.add(mid)

            for pt, orig_v, from_keyname, from_shape in union_ordered:
                union_fields += 1
                dot_path = _format_dot_path(pt)
                is_exempt = _is_exempt(mid, pt, ex_map)

                # 1) Shape-matched zero substitution
                union_zero_subs += 1
                z_var = zero_like_value(orig_v)
                out_uz = eval_callable(mid, set_value_by_tuple(base_ev, pt, z_var), authority=auth)
                if is_exempt:
                    union_zero_exempt += 1
                elif out_uz.state == GateState.SATISFIED:
                    union_zero_accepted.append(
                        {
                            "must_id": mid,
                            "path": dot_path,
                            "from_keyname": from_keyname,
                            "from_shape": from_shape,
                            "orig": repr(orig_v),
                        }
                    )
                else:
                    union_zero_rejected += 1

                # 2) Zero-in-list substitution for list/tuple fields
                if isinstance(orig_v, (list, tuple)):
                    zero_in_list_subs += 1
                    zil_list = list(orig_v) + [ZERO_PREFIXED]
                    zil_val: Any = tuple(zil_list) if isinstance(orig_v, tuple) else zil_list
                    out_zil = eval_callable(mid, set_value_by_tuple(base_ev, pt, zil_val), authority=auth)
                    if is_exempt:
                        zero_in_list_exempt += 1
                    elif out_zil.state == GateState.SATISFIED:
                        zero_in_list_accepted.append(
                            {
                                "must_id": mid,
                                "path": dot_path,
                                "orig": repr(orig_v),
                            }
                        )
                    else:
                        zero_in_list_rejected += 1

                # 3) "" and None substitution (must ONLY accept verified inert keys)
                for label, var in (("empty_str", ""), ("none", None)):
                    try:
                        out_en = eval_callable(mid, set_value_by_tuple(base_ev, pt, var), authority=auth)
                    except Exception:
                        continue
                    if out_en.state == GateState.SATISFIED:
                        top_key = str(pt[0])
                        is_inert = (mid, top_key) in inert_set or (mid, dot_path) in inert_set
                        entry = {
                            "must_id": mid,
                            "path": dot_path,
                            "top_key": top_key,
                            "variant": label,
                            "orig": repr(orig_v),
                            "inert": is_inert,
                        }
                        empty_or_none_accepted.append(entry)
                        if not is_inert and not is_exempt:
                            unjustified_empty_or_none_accepted.append(entry)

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
        "keyname_musts_scanned": len(keyname_musts),
        "keyname_fields_scanned": keyname_fields,
        "union_musts_scanned": len(union_musts),
        "union_fields_scanned": union_fields,
        "union_zero_substitutions": union_zero_subs,
        "union_zero_rejected": union_zero_rejected,
        "union_zero_exempt": union_zero_exempt,
        "union_zero_accepted_count": len(union_zero_accepted),
        "union_zero_accepted": union_zero_accepted,
        "zero_in_list_substitutions": zero_in_list_subs,
        "zero_in_list_rejected": zero_in_list_rejected,
        "zero_in_list_exempt": zero_in_list_exempt,
        "zero_in_list_accepted_count": len(zero_in_list_accepted),
        "zero_in_list_accepted": zero_in_list_accepted,
        "empty_or_none_accepted": empty_or_none_accepted,
        "empty_or_none_accepted_count": len(empty_or_none_accepted),
        "unjustified_empty_or_none_accepted": unjustified_empty_or_none_accepted,
        "unjustified_empty_or_none_accepted_count": len(unjustified_empty_or_none_accepted),
        "ok": (
            len(accepted) == 0
            and len(type_confused_accepted) == 0
            and len(union_zero_accepted) == 0
            and len(zero_in_list_accepted) == 0
            and len(unjustified_empty_or_none_accepted) == 0
        ),
    }


def main() -> int:
    res = run_zero_digest_substitution_scan()
    print("=== M2/N2 ZERO-DIGEST SUBSTITUTION SCAN V2 ===")
    print(f"MUSTS_HAPPY={res['musts_total_happy']} MUSTS_SCANNED_SHAPE={res['musts_scanned_with_digests']}")
    print(
        f"KEYNAME_MUSTS={res['keyname_musts_scanned']} KEYNAME_FIELDS={res['keyname_fields_scanned']} | "
        f"UNION_MUSTS={res['union_musts_scanned']} UNION_FIELDS={res['union_fields_scanned']}"
    )
    print(
        f"SHAPE_ZERO_SUBS={res['substitutions']} REJECTED={res['rejected']} "
        f"EXEMPT={res['exempt']} ACCEPTED={res['accepted_count']}"
    )
    print(
        f"UNION_ZERO_SUBS={res['union_zero_substitutions']} REJECTED={res['union_zero_rejected']} "
        f"EXEMPT={res['union_zero_exempt']} ACCEPTED={res['union_zero_accepted_count']}"
    )
    print(
        f"ZERO_IN_LIST_SUBS={res['zero_in_list_substitutions']} REJECTED={res['zero_in_list_rejected']} "
        f"EXEMPT={res['zero_in_list_exempt']} ACCEPTED={res['zero_in_list_accepted_count']}"
    )
    print(
        f"TYPE_CONFUSED_SUBS={res['type_confused_substitutions']} "
        f"REJECTED={res['type_confused_rejected']} "
        f"EXEMPT={res['type_confused_exempt']} "
        f"ACCEPTED={res['type_confused_accepted_count']} "
        f"BY_VARIANT={res['variant_accepted_counts']}"
    )
    print(
        f"EMPTY_OR_NONE_ACCEPTED={res['empty_or_none_accepted_count']} "
        f"UNJUSTIFIED={res['unjustified_empty_or_none_accepted_count']}"
    )
    for row in res["empty_or_none_accepted"]:
        print(
            f"  EMPTY_OR_NONE: must_id={row['must_id']} path={row['path']} "
            f"variant={row['variant']} inert={row['inert']} orig={row['orig']}"
        )
    if res["accepted"]:
        for item in res["accepted"]:
            print(f"  FAIL_SHAPE_ZERO_ACCEPT: {item}")
    if res["union_zero_accepted"]:
        for item in res["union_zero_accepted"]:
            print(f"  FAIL_UNION_ZERO_ACCEPT: {item}")
    if res["zero_in_list_accepted"]:
        for item in res["zero_in_list_accepted"]:
            print(f"  FAIL_ZERO_IN_LIST_ACCEPT: {item}")
    if res["type_confused_accepted"]:
        for item in res["type_confused_accepted"]:
            print(f"  FAIL_TYPE_ACCEPT: {item}")
    if res["unjustified_empty_or_none_accepted"]:
        for item in res["unjustified_empty_or_none_accepted"]:
            print(f"  FAIL_UNJUSTIFIED_EMPTY_NONE: {item}")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
