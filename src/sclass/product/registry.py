"""Unified WI-100 product MUST registry for all 195 active S-Class MUSTs.

Gate vocabulary reconciliation (T2):
- Product GateState (src/sclass/product/gate.py) defines 3 states:
  SATISFIED, MISSING, BLOCKED_ON_HUMAN.
- Master F5 (PD-F5-005, master:L672, L684) defines DENIED as a kernel
  ExecutionGate / ReleaseEvaluation authority state:
  "F5-T5a | F5-FT5a kernel ExecutionGate=DENIED, product check SATISFIED |
  combined DENIED; kernel authority wins". Product gates never emit DENIED;
  kernel authority overrides product SATISFIED.
- Master Ch.5 (PD-CH5-005, master:L3641) defines NOT_APPLICABLE for metric
  derivation with zero denominators ("mark zero denominators NOT_APPLICABLE"),
  not as a product GateState.
"""
from __future__ import annotations

import csv
import importlib
import pathlib
import re
import time
from dataclasses import dataclass
from enum import Enum
from types import MappingProxyType
from typing import Any, Callable, Dict, Iterable, Mapping, Optional, Tuple

from sclass.config.canonical import is_zero_digest
from sclass.product.gate import GateOutput, GateState
from sclass.product.registry_single_dict_keys import SINGLE_DICT_ALLOWED_KEYS
from sclass.product.registry_table import REGISTRY_TABLE_ROWS
from sclass.qualification.trust_keys import (
    SignatureBlock,
    signature_preimage_bytes,
    verify_ed25519_with_runtime,
)

MAX_EVIDENCE_KEYS = 10000
REGISTRY_AUTHORITY_DOMAIN = "sclass/registry-authority/v1"
REGISTRY_AUTHORITY_SCOPE = "sclass.product.registry"


class ProductReleaseVerdict(Enum):
    """Product-level release readiness verdict distinguishing READY from PARTIAL and BLOCKED."""

    READY = "READY"
    PARTIAL = "PARTIAL"
    BLOCKED = "BLOCKED"
    BLOCKED_ON_HUMAN = "BLOCKED_ON_HUMAN"


def to_kernel_release_verdict(verdict: ProductReleaseVerdict) -> Any:
    """Map ProductReleaseVerdict to frozen semantics S.ReleaseVerdict (non-READY -> BLOCKED)."""
    import sclass_semantics_v6_0_1 as S

    if verdict is ProductReleaseVerdict.READY:
        return S.ReleaseVerdict.READY
    return S.ReleaseVerdict.BLOCKED


@dataclass(frozen=True)
class RegistryAuthorityAttestation:
    """Signed capability attestation verified by the frozen runtime Ed25519 verifier."""

    issuer_key_id: str
    trust_root: str
    scope: str
    nonce: str
    issued_at_ns: int
    expires_at_ns: int
    signature: SignatureBlock


class RegistryAuthority:
    """Unforgeable capability authorizing registry.evaluate() after Ed25519 key verification."""

    __slots__ = ("_attestation", "_verified_key_id", "_verified_trust_root")

    def __init__(
        self,
        attestation: RegistryAuthorityAttestation,
    ) -> None:
        if type(attestation) is not RegistryAuthorityAttestation:
            raise PermissionError("RegistryAuthority requires a RegistryAuthorityAttestation instance")
        if attestation.scope != REGISTRY_AUTHORITY_SCOPE:
            raise PermissionError(f"Invalid RegistryAuthority scope: {attestation.scope!r}")
        if (
            type(attestation.nonce) is not str
            or not attestation.nonce.strip()
            or type(attestation.issued_at_ns) is not int
            or type(attestation.expires_at_ns) is not int
        ):
            raise PermissionError("Malformed RegistryAuthority attestation fields")
        now_ns = time.time_ns()
        if attestation.issued_at_ns > now_ns or attestation.expires_at_ns <= now_ns:
            raise PermissionError("RegistryAuthority attestation is expired or not yet valid")
        if type(attestation.signature) is not SignatureBlock:
            raise PermissionError("RegistryAuthority requires a canonical SignatureBlock")
        if (
            attestation.signature.key_id != attestation.issuer_key_id
            or attestation.signature.trust_root != attestation.trust_root
        ):
            raise PermissionError("RegistryAuthority attestation key identity mismatch")

        msg = signature_preimage_bytes(
            REGISTRY_AUTHORITY_DOMAIN,
            (
                attestation.issuer_key_id,
                attestation.trust_root,
                attestation.scope,
                attestation.nonce,
                attestation.issued_at_ns,
                attestation.expires_at_ns,
            ),
        )
        ok, reason = verify_ed25519_with_runtime(
            attestation.signature,
            msg,
        )
        if not ok:
            raise PermissionError(f"RegistryAuthority Ed25519 verification failed: {reason}")
        self._attestation = attestation
        self._verified_key_id = attestation.issuer_key_id
        self._verified_trust_root = attestation.trust_root

    def _is_verified(self) -> bool:
        return bool(
            hasattr(self, "_verified_key_id")
            and hasattr(self, "_verified_trust_root")
            and self._verified_key_id
            and self._verified_trust_root
        )


@dataclass(frozen=True)
class MustEntry:
    must_id: str
    block: str
    plane: str
    wi: str
    module: str
    function_name: str
    line: int
    param_names: Tuple[str, ...]
    status_in_registry: str
    needs_engine: bool = False
    class_kind: str = "M"


@dataclass(frozen=True)
class ReleaseVerdictResult:
    verdict: str  # "READY" | "PARTIAL" | "BLOCKED" | "BLOCKED_ON_HUMAN"
    complete: bool = False
    missing_musts: Tuple[str, ...] = ()
    blocked_musts: Tuple[str, ...] = ()
    satisfied_musts: Tuple[str, ...] = ()


def _build_index() -> Tuple[Tuple[MustEntry, ...], Mapping[str, Dict[str, Any]]]:
    entries = []
    by_id: Dict[str, Dict[str, Any]] = {}
    for row in REGISTRY_TABLE_ROWS:
        entry = MustEntry(
            must_id=row["must_id"],
            block=row["block"],
            plane=row["plane"],
            wi=row["wi"],
            module=row["module"],
            function_name=row["function_name"],
            line=int(row["line"]),
            param_names=tuple(row["param_names"]),
            status_in_registry=row["status_in_registry"],
            needs_engine=bool(row["needs_engine"]),
            class_kind=row["class_kind"],
        )
        entries.append(entry)
        by_id[row["must_id"]] = row
    return tuple(entries), MappingProxyType(by_id)


_MUST_ENTRIES, _INDEX_BY_ID = _build_index()


def list_musts() -> Tuple[MustEntry, ...]:
    """Return frozen, sorted tuple of all 195 active MUST entries."""
    return _MUST_ENTRIES


_DEFAULT_ZERO_DIGEST_EXEMPTIONS_PATH = (
    pathlib.Path(__file__).resolve().parents[3] / "product" / "ZERO-DIGEST-EXEMPTIONS.csv"
)
_EXEMPTIONS_CACHE: Dict[pathlib.Path, Tuple[Optional[Tuple[int, int]], frozenset[Tuple[str, str]]]] = {}


def load_zero_digest_exemptions_set(
    exemptions_path: pathlib.Path = _DEFAULT_ZERO_DIGEST_EXEMPTIONS_PATH,
) -> frozenset[Tuple[str, str]]:
    """Load committed non-decision-bearing (must_id, path) exemptions from CSV."""
    if not exemptions_path.is_file():
        return frozenset()
    st = exemptions_path.stat()
    sig = (st.st_mtime_ns, st.st_size)
    cached = _EXEMPTIONS_CACHE.get(exemptions_path)
    if cached is not None and cached[0] == sig:
        return cached[1]
    out: set[Tuple[str, str]] = set()
    with exemptions_path.open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            mid = (row.get("must_id") or "").strip()
            path = (row.get("path") or "").strip()
            if mid and path:
                out.add((mid, path))
    frozen = frozenset(out)
    _EXEMPTIONS_CACHE[exemptions_path] = (sig, frozen)
    return frozen


def _is_zero_bytes_digest(obj: bytes | bytearray) -> bool:
    """Return True iff bytes/bytearray is 32 zero bytes, 64 ASCII zeros, or 'sha256:'+64 ASCII zeros."""
    raw = bytes(obj)
    if len(raw) == 32 and not any(raw):
        return True
    try:
        return is_zero_digest(raw.decode("ascii"))
    except UnicodeDecodeError:
        return False


def _is_zero_leaf_exempt(
    must_id: str,
    path: str,
    exemptions: frozenset[Tuple[str, str]],
) -> bool:
    dot_alias = re.sub(r"\[(\d+)\]", r".\1", path)
    return (must_id, path) in exemptions or (must_id, dot_alias) in exemptions


def find_zero_digest_evidence_path(
    obj: object,
    *,
    must_id: str = "",
    exemptions: frozenset[Tuple[str, str]] = frozenset(),
    path: str = "",
) -> Optional[str]:
    """Recursively return the dotted/indexed path of the first unexempted zero digest (str, bytes, or key)."""
    is_zero = False
    if isinstance(obj, str):
        is_zero = is_zero_digest(str.__str__(obj))
    elif isinstance(obj, (bytes, bytearray)):
        is_zero = _is_zero_bytes_digest(obj)
    if is_zero:
        if _is_zero_leaf_exempt(must_id, path, exemptions):
            return None
        return path or "<root>"
    if isinstance(obj, Mapping):
        for k, v in obj.items():
            key_str = (
                str.__str__(k)
                if isinstance(k, str)
                else (repr(bytes(k)) if isinstance(k, (bytes, bytearray)) else str(k))
            )
            sub = f"{path}.{key_str}" if path else key_str
            key_hit = find_zero_digest_evidence_path(
                k, must_id=must_id, exemptions=exemptions, path=f"{sub}#key"
            )
            if key_hit is not None:
                return key_hit
            hit = find_zero_digest_evidence_path(
                v, must_id=must_id, exemptions=exemptions, path=sub
            )
            if hit is not None:
                return hit
    elif isinstance(obj, (list, tuple)):
        for idx, item in enumerate(obj):
            sub = f"{path}[{idx}]" if path else f"[{idx}]"
            hit = find_zero_digest_evidence_path(
                item, must_id=must_id, exemptions=exemptions, path=sub
            )
            if hit is not None:
                return hit
    elif isinstance(obj, (set, frozenset)):
        for idx, item in enumerate(sorted(obj, key=repr)):
            sub = f"{path}[{idx}]" if path else f"[{idx}]"
            hit = find_zero_digest_evidence_path(
                item, must_id=must_id, exemptions=exemptions, path=sub
            )
            if hit is not None:
                return hit
    return None


def _missing(must_id: Optional[str], detail: str) -> GateOutput:
    return GateOutput(
        state=GateState.MISSING,
        must_id=must_id,
        detail=detail,
        failures=[f"MISSING[{must_id}]"] if must_id else ["MISSING"],
    )


def evaluate(
    must_id: str,
    evidence: Mapping[str, object] | None,
    *,
    authority: object | None = None,
) -> GateOutput:
    """Single entry point evaluating any of the 195 active MUSTs fail-closed."""
    if not isinstance(must_id, str) or not must_id or must_id != must_id.strip():
        return _missing(None, "invalid_must_id")
    row = _INDEX_BY_ID.get(must_id)
    if row is None:
        return _missing(must_id, "unknown_must_id")
    if row["status_in_registry"] != "IMPLEMENTED":
        return _missing(must_id, "not_implemented")
    if type(authority) is not RegistryAuthority or not authority._is_verified():
        return _missing(must_id, "missing_or_invalid_authority")
    if not isinstance(evidence, Mapping):
        return _missing(must_id, "evidence_not_mapping")
    if len(evidence) > MAX_EVIDENCE_KEYS:
        return _missing(must_id, "evidence_key_limit_exceeded")
    for k in evidence.keys():
        if not isinstance(k, str):
            return _missing(must_id, "non_string_evidence_key")

    zero_hit = find_zero_digest_evidence_path(
        evidence,
        must_id=must_id,
        exemptions=load_zero_digest_exemptions_set(),
    )
    if zero_hit is not None:
        return _missing(must_id, f"ZERO_DIGEST_EVIDENCE:{zero_hit}")

    if row["needs_engine"]:
        from sclass.qualification.adapter_registry import has_qualified_adapter_for_must

        adapter_ref = evidence.get("adapter_ref")
        ok_eng, eng_reason = has_qualified_adapter_for_must(
            must_id,
            adapter_ref=adapter_ref if isinstance(adapter_ref, Mapping) else None,
        )
        if not ok_eng:
            return _missing(must_id, eng_reason)

    try:
        mod = importlib.import_module(row["module"])
        fn: Callable[..., Any] = getattr(mod, row["function_name"])
        mod_auth = getattr(mod, "QUALIFIED_EVALUATOR_BOUNDARY", None)
        call_auth = mod_auth

        strip_ref = row["needs_engine"] and "adapter_ref" not in row["param_names"]
        eval_evidence: Dict[str, Any] = {
            k: v for k, v in evidence.items() if not (strip_ref and k == "adapter_ref")
        }

        if row["single_dict_param"]:
            allowed_sd = SINGLE_DICT_ALLOWED_KEYS.get(must_id)
            if allowed_sd is not None:
                extra_keys = set(eval_evidence.keys()) - allowed_sd
                if extra_keys:
                    return _missing(must_id, f"unexpected evidence key: {sorted(extra_keys)}")
            param_name = row["pos_names"][0]
            ro_ev = MappingProxyType(eval_evidence)
            if "authority" in row["kw_names"] or "authority" in row["pos_names"]:
                res = fn(**{param_name: ro_ev, "authority": call_auth})
            elif "caller_authority" in row["kw_names"] or "caller_authority" in row["pos_names"]:
                res = fn(**{param_name: ro_ev, "caller_authority": call_auth})
            else:
                res = fn(**{param_name: ro_ev})
        else:
            allowed_keys = set(row["param_names"]) - {"authority", "caller_authority"}
            extra_keys = set(eval_evidence.keys()) - allowed_keys
            if extra_keys:
                return _missing(must_id, f"unexpected evidence key: {sorted(extra_keys)}")
            kwargs: Dict[str, Any] = {}
            for p in row["pos_names"]:
                if p == "authority":
                    kwargs["authority"] = call_auth
                elif p == "caller_authority":
                    kwargs["caller_authority"] = call_auth
                else:
                    kwargs[p] = eval_evidence.get(p, None)
            for k in row["kw_names"]:
                if k == "authority":
                    kwargs["authority"] = call_auth
                elif k == "caller_authority":
                    kwargs["caller_authority"] = call_auth
                elif k in eval_evidence:
                    kwargs[k] = eval_evidence[k]
            res = fn(**kwargs)
    except Exception as exc:
        return _missing(must_id, f"evaluator_exception:{type(exc).__name__}")

    if not isinstance(res, GateOutput) or not isinstance(res.state, GateState):
        return _missing(must_id, "invalid_evaluator_output")
    return res


def release_verdict(
    evidence_by_must: Mapping[str, Mapping[str, object]] | None,
    *,
    authority: object | None = None,
    required: Iterable[str] | None = None,
) -> ReleaseVerdictResult:
    """Compute release verdict across required MUSTs (default: all 195)."""
    req_ids = (
        tuple(dict.fromkeys(required))
        if required is not None
        else tuple(e.must_id for e in _MUST_ENTRIES)
    )
    all_ids = {e.must_id for e in _MUST_ENTRIES}
    complete = set(req_ids) == all_ids
    if not isinstance(evidence_by_must, Mapping):
        return ReleaseVerdictResult(verdict="BLOCKED", complete=complete, missing_musts=req_ids)

    missing: list[str] = []
    blocked: list[str] = []
    satisfied: list[str] = []

    for mid in req_ids:
        ev = evidence_by_must.get(mid) if isinstance(mid, str) else None
        out = evaluate(mid, ev, authority=authority)
        if out.state == GateState.SATISFIED:
            satisfied.append(mid)
        elif out.state == GateState.BLOCKED_ON_HUMAN:
            blocked.append(mid)
        else:
            missing.append(mid)

    if missing:
        verdict = "BLOCKED"
    elif blocked:
        verdict = "BLOCKED_ON_HUMAN"
    elif complete:
        verdict = "READY"
    else:
        verdict = "PARTIAL"
    return ReleaseVerdictResult(
        verdict=verdict,
        complete=complete,
        missing_musts=tuple(missing),
        blocked_musts=tuple(blocked),
        satisfied_musts=tuple(satisfied),
    )


PHASE_AGGREGATE_GATE_MAP: Mapping[str, Tuple[str, str]] = MappingProxyType({
    "P0A": ("sclass.product.lifecycle_p0a", "evaluate_p0a_gate"),
    "P0B": ("sclass.product.lifecycle_p0b", "evaluate_p0b_gate"),
    "P1_P4": ("sclass.product.lifecycle_p1_p4", "evaluate_p1_p4_gate"),
    "P3A": ("sclass.product.lifecycle_p3a", "evaluate_p3a_gate"),
    "P3B": ("sclass.product.lifecycle_p3b", "evaluate_p3b_gate"),
    "P3C_P8_P10": ("sclass.product.lifecycle_p3c_p8_p10", "evaluate_p3c_p8_p10_gate"),
    "P5": ("sclass.product.lifecycle_p5", "evaluate_p5_gate"),
    "P6": ("sclass.product.lifecycle_p6", "evaluate_p6_gate"),
    "P7": ("sclass.product.lifecycle_p7", "evaluate_p7_gate"),
    "P11": ("sclass.product.lifecycle_p11", "evaluate_p11_gate"),
    "B4_C": ("sclass.product.lifecycle_phase_admission", "evaluate_b4_c_gate"),
})


def evaluate_phase_aggregate_gate(
    phase_group: str,
    payload: Mapping[str, Any],
    *,
    authority: object | None = None,
) -> Any:
    """Authorized entrypoint wiring all 11 lifecycle aggregate gate wrappers through RegistryAuthority."""
    if not isinstance(phase_group, str) or phase_group not in PHASE_AGGREGATE_GATE_MAP:
        return _missing(phase_group if isinstance(phase_group, str) else None, "unknown_phase_aggregate")
    if type(authority) is not RegistryAuthority or not authority._is_verified():
        return _missing(phase_group, "missing_or_invalid_authority")
    if not isinstance(payload, Mapping):
        return _missing(phase_group, "payload_not_mapping")
    zero_hit = find_zero_digest_evidence_path(
        payload,
        must_id=phase_group,
        exemptions=load_zero_digest_exemptions_set(),
    )
    if zero_hit is not None:
        return _missing(phase_group, f"ZERO_DIGEST_EVIDENCE:{zero_hit}")
    mod_name, fn_name = PHASE_AGGREGATE_GATE_MAP[phase_group]
    mod = importlib.import_module(mod_name)
    fn = getattr(mod, fn_name)
    return fn(payload, authority=getattr(mod, "QUALIFIED_EVALUATOR_BOUNDARY", None))
