"""Workspace-local append-only hash-chained knowledge pack decision log (SD-2 / B7-R16).

Rank 7 — zero imports from ``sclass.product`` or ``sclass.lifecycle.authority``.
Pack lifecycle labels remain pure projections over evidence including these records (E4).
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import pathlib
from typing import Any, Mapping, Optional

from sclass.config.canonical import canonical_json_bytes, sha256_prefixed, strict_json_loads

VALID_DECISION_ACTIONS = frozenset({"ACTIVATE", "REVOKE", "MIGRATE"})
REQUIRED_DECISION_KEYS = frozenset({
    "action",
    "pack_id",
    "version",
    "manifest_bytes_digest",
    "content_digest",
    "evidence_digest",
    "kernel_version",
    "stack_id",
    "authority_bundle_digest",
    "prev_record_digest",
    "record_digest",
})
GENESIS_DECISION_DIGEST = "GENESIS"


@dataclass(frozen=True)
class DecisionLogState:
    """Verified snapshot of a workspace decision log."""

    log_path: pathlib.Path
    records: tuple[dict[str, Any], ...]
    valid: bool
    head_digest: str
    reasons: tuple[str, ...]


def default_decision_log_path(workspace_root: pathlib.Path | str) -> pathlib.Path:
    """Return the single canonical path ``<workspace>/.sclass/knowledge/decisions.jsonl``."""
    return pathlib.Path(workspace_root) / ".sclass" / "knowledge" / "decisions.jsonl"


def _compute_record_digest(record_without_digest: Mapping[str, Any]) -> str:
    return sha256_prefixed(canonical_json_bytes(dict(record_without_digest)))


def load_decision_log(log_path: pathlib.Path | str) -> DecisionLogState:
    """Load and hash-chain-verify the append-only decision log. Fail closed on any corruption."""
    path = pathlib.Path(log_path)
    if not path.exists():
        return DecisionLogState(
            log_path=path,
            records=(),
            valid=True,
            head_digest=GENESIS_DECISION_DIGEST,
            reasons=(),
        )
    if not path.is_file():
        return DecisionLogState(
            log_path=path,
            records=(),
            valid=False,
            head_digest=GENESIS_DECISION_DIGEST,
            reasons=("decision_log_invalid:not_regular_file",),
        )
    try:
        raw_text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return DecisionLogState(
            log_path=path,
            records=(),
            valid=False,
            head_digest=GENESIS_DECISION_DIGEST,
            reasons=(f"decision_log_invalid:read_error:{type(exc).__name__}",),
        )

    lines = [ln for ln in raw_text.splitlines() if ln.strip()]
    prev = GENESIS_DECISION_DIGEST
    parsed_records: list[dict[str, Any]] = []
    for idx, line in enumerate(lines):
        try:
            obj = strict_json_loads(line)
        except (ValueError, TypeError) as exc:
            return DecisionLogState(
                log_path=path,
                records=(),
                valid=False,
                head_digest=prev,
                reasons=(f"decision_log_invalid:line_{idx}_json:{type(exc).__name__}",),
            )
        if not isinstance(obj, dict):
            return DecisionLogState(
                log_path=path,
                records=(),
                valid=False,
                head_digest=prev,
                reasons=(f"decision_log_invalid:line_{idx}_not_object",),
            )
        if set(obj.keys()) != REQUIRED_DECISION_KEYS:
            return DecisionLogState(
                log_path=path,
                records=(),
                valid=False,
                head_digest=prev,
                reasons=(f"decision_log_invalid:line_{idx}_keys_mismatch",),
            )
        if any(type(v) is not str or not v for v in obj.values()):
            return DecisionLogState(
                log_path=path,
                records=(),
                valid=False,
                head_digest=prev,
                reasons=(f"decision_log_invalid:line_{idx}_invalid_field_type",),
            )
        if obj["action"] not in VALID_DECISION_ACTIONS:
            return DecisionLogState(
                log_path=path,
                records=(),
                valid=False,
                head_digest=prev,
                reasons=(f"decision_log_invalid:line_{idx}_invalid_action",),
            )
        if obj["prev_record_digest"] != prev:
            return DecisionLogState(
                log_path=path,
                records=(),
                valid=False,
                head_digest=prev,
                reasons=(f"decision_log_invalid:line_{idx}_chain_break",),
            )
        body = {k: v for k, v in obj.items() if k != "record_digest"}
        expected_dig = _compute_record_digest(body)
        if obj["record_digest"] != expected_dig:
            return DecisionLogState(
                log_path=path,
                records=(),
                valid=False,
                head_digest=prev,
                reasons=(f"decision_log_invalid:line_{idx}_digest_mismatch",),
            )
        prev = expected_dig
        parsed_records.append(obj)

    return DecisionLogState(
        log_path=path,
        records=tuple(parsed_records),
        valid=True,
        head_digest=prev,
        reasons=(),
    )


def append_decision_record(
    log_path: pathlib.Path | str,
    *,
    action: str,
    pack_id: str,
    version: str,
    manifest_bytes_digest: str,
    content_digest: str,
    evidence_digest: str,
    kernel_version: str,
    stack_id: str,
    authority_bundle_digest: str,
) -> dict[str, Any]:
    """Append a hash-chained ACTIVATE/REVOKE record; refuses to append onto a corrupt log."""
    if type(action) is not str or action not in VALID_DECISION_ACTIONS:
        raise ValueError(f"invalid decision action: {action!r}")
    state = load_decision_log(log_path)
    if not state.valid:
        raise ValueError(",".join(state.reasons))

    body: dict[str, str] = {
        "action": action,
        "authority_bundle_digest": str(authority_bundle_digest),
        "content_digest": str(content_digest),
        "evidence_digest": str(evidence_digest),
        "kernel_version": str(kernel_version),
        "manifest_bytes_digest": str(manifest_bytes_digest),
        "pack_id": str(pack_id),
        "prev_record_digest": state.head_digest,
        "stack_id": str(stack_id),
        "version": str(version),
    }
    if any(not v for v in body.values()):
        raise ValueError("all decision record fields must be non-empty strings")
    if action == "MIGRATE":
        ev_d = body["evidence_digest"]
        if not (len(ev_d) == 71 and ev_d.startswith("sha256:") and all(c in "0123456789abcdef" for c in ev_d[7:]) and ev_d != "sha256:" + "0" * 64):
            raise ValueError("MIGRATE requires a non-zero lowercase sha256 projection digest in evidence_digest")
    body["record_digest"] = _compute_record_digest(body)

    path = pathlib.Path(log_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(body, sort_keys=True, separators=(",", ":")) + "\n"
    with path.open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(line)
    return body


def derive_pack_decision_state(
    log_state: DecisionLogState,
    *,
    pack_id: str,
    version: Optional[str] = None,
    manifest_bytes_digest: Optional[str] = None,
    content_digest: Optional[str] = None,
    evidence_digest: Optional[str] = None,
    kernel_version: Optional[str] = None,
    stack_id: Optional[str] = None,
) -> tuple[bool, bool, tuple[dict[str, Any], ...], tuple[str, ...]]:
    """Derive ``(activated, revoked, revocation_records, reasons)`` from the decision log.

    Fail closed: a corrupt log treats every pack as NOT activated and REVOKED.
    SD-9: REVOKE is sticky for ``(pack_id, version)`` — a later ACTIVATE cannot undo it.
    ACTIVATE counts only when all three bound digests match the current pack identically.
    """
    if not log_state.valid:
        fail_rev = {
            "pack_id": pack_id,
            "version": version if version else "*",
            "effective": True,
            "reason": "decision_log_invalid",
        }
        return False, True, (fail_rev,), log_state.reasons

    digests_bound = (
        type(manifest_bytes_digest) is str and bool(manifest_bytes_digest)
        and type(content_digest) is str and bool(content_digest)
        and type(evidence_digest) is str and bool(evidence_digest)
    )
    matched_activate = False
    rev_recs: list[dict[str, Any]] = []
    for rec in log_state.records:
        if rec["pack_id"] != pack_id:
            continue
        if version is not None and rec["version"] != version:
            continue
        act = rec["action"]
        if act == "REVOKE":
            rev_recs.append({
                "pack_id": rec["pack_id"],
                "version": rec["version"],
                "effective": True,
                "record_digest": rec["record_digest"],
                "authority_bundle_digest": rec["authority_bundle_digest"],
            })
        elif act == "ACTIVATE" and digests_bound:
            k_ok = (kernel_version is None) or (rec["kernel_version"] == kernel_version)
            s_ok = (stack_id is None) or (rec["stack_id"] == stack_id)
            if (
                rec["manifest_bytes_digest"] == manifest_bytes_digest
                and rec["content_digest"] == content_digest
                and rec["evidence_digest"] == evidence_digest
                and k_ok
                and s_ok
            ):
                matched_activate = True
    if rev_recs:
        return False, True, tuple(rev_recs), ("pack_revoked_by_decision_log",)
    return matched_activate, False, (), ()
