"""X3 Session S3: Exact-outcome mutation-kill & branch-closure tests for sclass.qualification.adapter_registry."""
from __future__ import annotations

import copy
import importlib.util
import json
import os
import pathlib
import subprocess
import sys

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from sclass.qualification import adapter_registry as ar
from sclass.qualification.conformance_runner import ConformanceSuiteResult, ConformanceVerdict
from sclass.qualification.contract_constants import ADDITIONAL_PRODUCT_TESTS, FROZEN_ADAPTER_TESTS
from sclass.qualification.f10_validation import compute_sha256_json
from tests.helpers.f10_approval_payload import build_approval_context_payload
from sclass.qualification.facts import FactsVerdict, FactsVerificationResult
from sclass.qualification.record_generator import ORDERED_16_FIELDS, generate_qualification_record
from sclass.qualification.sandbox_runner import SandboxInstallResult, SandboxVerdict

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
MOD_PATH = REPO_ROOT / "src" / "sclass" / "qualification" / "adapter_registry.py"
DIG_A = f"sha256:{'a' * 64}"
DIG_B = f"sha256:{'b' * 64}"
SHA_C = "c" * 64


def _make_keys(tmp_path: pathlib.Path, *, key_id: str = "k1", trust_root: str = "r1", principal_id: str = "alice") -> tuple[Ed25519PrivateKey, pathlib.Path]:
    priv = Ed25519PrivateKey.generate()
    pub_hex = priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()
    kf = tmp_path / "trusted_keys.json"
    kf.write_text(
        json.dumps({
            "schema_version": "1.0",
            "trusted_keys": [{
                "key_id": key_id,
                "trust_root": trust_root,
                "principal_id": principal_id,
                "public_key_hex": pub_hex,
                "status": "ACTIVE",
            }],
        }),
        encoding="utf-8",
    )
    return priv, kf


def _make_qual_record(*, include_reviewer: bool = False) -> dict[str, object]:
    facts = FactsVerificationResult("demo", FactsVerdict.VERIFIED, (), "L2", "PERMISSIVE", ("MIT",), "1" * 40, SHA_C)
    sandbox = SandboxInstallResult(SandboxVerdict.VERIFIED, True, "BUBBLEWRAP", (), "tx.log", "b" * 64, "a" * 64, 1, 0)
    conf = ConformanceSuiteResult(
        adapter_id="demo",
        adapter_version="1.0.0",
        adapter_digest="a" * 64,
        category="schema validators",
        verdict=ConformanceVerdict.QUALIFIED,
        frozen_results={k: {"result": "PASS"} for k in FROZEN_ADAPTER_TESTS},
        additional_results={k: {"result": "PASS"} for k in ADDITIONAL_PRODUCT_TESTS},
        provenance_bindings=(),
        latency_breaches=(),
        failure_reasons=(),
        report_digest=SHA_C,
    )
    vals = {}
    refs = {}
    for f in ORDERED_16_FIELDS:
        if f in ("qualification_status", "record_digest"):
            continue
        if f == "reviewer_reference" and not include_reviewer:
            continue
        vals[f] = f"v-{f}"
        refs[f] = {"file_path": f"{f}.json", "sha256": SHA_C}
    return generate_qualification_record(
        tool_id="demo",
        category="schema validators",
        as_of="2026-12-23",
        facts_result=facts,
        sandbox_result=sandbox,
        conformance_result=conf,
        field_values=vals,
        field_evidence_refs=refs,
    )


def _write_store(path: pathlib.Path, adapters: dict[str, object], *, schema_version: str = "1.0", digest_override: str | None = None) -> pathlib.Path:
    body = {"schema_version": schema_version, "adapters": adapters}
    dig = digest_override if digest_override is not None else compute_sha256_json(body)
    path.write_text(json.dumps({**body, "registry_digest": dig}, indent=2) + "\n", encoding="utf-8", newline="\n")
    return path


def _valid_entry(priv: Ed25519PrivateKey, aid: str = "adp1", **overrides: object) -> dict[str, object]:
    entry: dict[str, object] = {
        "adapter_id": aid,
        "adapter_version": "1.0.0",
        "adapter_digest": DIG_A,
        "category": "schema validators",
        "qualification_record_ref": "rec/adp1.json",
        "record_digest": DIG_B,
        "approval_set_digest": SHA_C,
        "status": "QUALIFIED",
    }
    entry.update(overrides)
    preimage = ar.signature_preimage_bytes(ar.ADAPTER_ENTRY_SIGNING_DOMAIN, ar._canonical_entry_tuple(entry))
    entry["entry_signature"] = {
        "algorithm": "ed25519",
        "key_id": "k1",
        "trust_root": "r1",
        "principal_id": "alice",
        "canonicalization_version": "c1",
        "signature_hex": priv.sign(preimage).hex(),
    }
    return entry


def test_adapter_registry_import_time_constants_and_probe() -> None:
    expected_default = REPO_ROOT / "product/qualification/qualified_adapters.json"
    assert ar.REPO_ROOT == REPO_ROOT
    assert ar.DEFAULT_REGISTRY_PATH == expected_default
    assert ar.ADAPTER_ENTRY_SIGNING_DOMAIN == "sclass/qualified-adapter-entry/v1"

    env = dict(os.environ)
    src_path = str(REPO_ROOT / "src")
    env["PYTHONPATH"] = f"{src_path}{os.pathsep}{env['PYTHONPATH']}" if env.get("PYTHONPATH") else src_path
    code = (
        "import sclass.qualification.adapter_registry as ar\n"
        "assert ar.DEFAULT_REGISTRY_PATH == ar.REPO_ROOT / 'product/qualification/qualified_adapters.json'\n"
        "assert ar.ADAPTER_ENTRY_SIGNING_DOMAIN == 'sclass/qualified-adapter-entry/v1'\n"
    )
    proc = subprocess.run([sys.executable, "-B", "-c", code], cwd=str(REPO_ROOT), env=env, capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"{proc.stdout}\n{proc.stderr}"

    probe_name = "_sclass_adapter_registry_cov_probe"
    spec = importlib.util.spec_from_file_location(probe_name, MOD_PATH)
    assert spec is not None and spec.loader is not None
    probe = importlib.util.module_from_spec(spec)
    sys.modules[probe_name] = probe
    try:
        spec.loader.exec_module(probe)
        assert probe.DEFAULT_REGISTRY_PATH == expected_default
        assert probe.ADAPTER_ENTRY_SIGNING_DOMAIN == "sclass/qualified-adapter-entry/v1"
    finally:
        sys.modules.pop(probe_name, None)


def test_write_empty_registry_exact_bytes(tmp_path: pathlib.Path) -> None:
    store = tmp_path / "a" / "b" / "c" / "reg.json"
    dig = ar.write_empty_registry(store)
    expected_body = {"schema_version": "1.0", "adapters": {}}
    expected_dig = compute_sha256_json(expected_body)
    assert dig == expected_dig
    raw = store.read_bytes()
    expected_text = json.dumps({**expected_body, "registry_digest": expected_dig}, sort_keys=True, indent=2) + "\n"
    assert raw == expected_text.encode("utf-8")
    assert b"\r\n" not in raw


def test_load_qualified_adapters_rejects_every_tamper_variant(tmp_path: pathlib.Path) -> None:
    priv, kf = _make_keys(tmp_path)

    # Missing file and directory (kills M0069)
    assert ar.load_qualified_adapters(tmp_path / "missing.json", trusted_keys_path=kf) == {}
    assert ar.load_qualified_adapters(tmp_path, trusted_keys_path=kf) == {}

    # Invalid JSON & non-dict JSON (kills M0074)
    bad_json = tmp_path / "bad.json"
    bad_json.write_text("{", encoding="utf-8")
    assert ar.load_qualified_adapters(bad_json, trusted_keys_path=kf) == {}
    arr_json = tmp_path / "arr.json"
    arr_json.write_text("[]", encoding="utf-8")
    assert ar.load_qualified_adapters(arr_json, trusted_keys_path=kf) == {}

    # Bad schema_version with a REAL valid signed entry (kills M0081, M0082, M0087)
    ok_e = _valid_entry(priv, aid="good")
    assert ar.load_qualified_adapters(_write_store(tmp_path / "sv.json", {"good": ok_e}, schema_version="2.0"), trusted_keys_path=kf) == {}
    bad_adp = tmp_path / "bad_adp.json"
    bad_adp.write_text(json.dumps({"schema_version": "1.0", "adapters": [], "registry_digest": SHA_C}), encoding="utf-8")
    assert ar.load_qualified_adapters(bad_adp, trusted_keys_path=kf) == {}
    assert ar.load_qualified_adapters(_write_store(tmp_path / "zdig.json", {}, digest_override="0" * 64), trusted_keys_path=kf) == {}
    assert ar.load_qualified_adapters(_write_store(tmp_path / "mdig.json", {}, digest_override=SHA_C), trusted_keys_path=kf) == {}

    # Valid entry mixed with every single invalid entry type (kills M0103 non-dict entry, missing required_str, mismatched id, bad cat, status, digest, sig)
    adapters_mix: dict[str, object] = {
        "good": ok_e,
        "non_dict": "not-a-dict",
        "blank_ver": _valid_entry(priv, aid="blank_ver", adapter_version="   "),
        "id_mismatch": _valid_entry(priv, aid="other_id"),
        "ext_cat": _valid_entry(priv, aid="ext_cat", category="security/supply-chain"),
        "unknown_cat": _valid_entry(priv, aid="unknown_cat", category="bogus"),
        "not_qual": _valid_entry(priv, aid="not_qual", status="UNVERIFIED"),
        "zero_adig": _valid_entry(priv, aid="zero_adig", adapter_digest="0" * 64),
        "zero_rdig": _valid_entry(priv, aid="zero_rdig", record_digest="0" * 64),
        "no_sig": {k: v for k, v in _valid_entry(priv, aid="no_sig").items() if k != "entry_signature"},
        "bad_sig": {**_valid_entry(priv, aid="bad_sig"), "entry_signature": {**_valid_entry(priv, aid="bad_sig")["entry_signature"], "signature_hex": "00" * 64}},  # type: ignore[dict-item]
    }
    store = _write_store(tmp_path / "mix.json", adapters_mix)
    loaded = ar.load_qualified_adapters(store, trusted_keys_path=kf)
    assert list(loaded.keys()) == ["good"]


def test_register_qualified_adapter_validation_and_success(tmp_path: pathlib.Path) -> None:
    priv, kf = _make_keys(tmp_path)
    store = tmp_path / "reg.json"
    rec = _make_qual_record(include_reviewer=False)
    ap = build_approval_context_payload(requester_principal_id="bob", approver_principal_id="alice", adapter_digest=DIG_A)

    base_kw: dict[str, object] = {
        "store_path": store,
        "adapter_id": "adp1",
        "adapter_version": "1.0.0",
        "adapter_digest": DIG_A,
        "category": "schema validators",
        "qualification_record_ref": "rec/adp1.json",
        "qualification_record": rec,
        "approval_set": ap["approval_set"],
        "approval_context": ap["approval_context"],
        "signing_private_key": priv,
        "signer_key_id": "k1",
        "signer_trust_root": "r1",
        "signer_principal_id": "alice",
        "trusted_keys_path": kf,
    }

    with pytest.raises(ValueError, match="adapter_id must be a non-empty string"):
        ar.register_qualified_adapter(**{**base_kw, "adapter_id": " "})  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="adapter_version must be a non-empty string"):
        ar.register_qualified_adapter(**{**base_kw, "adapter_version": ""})  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="adapter_digest must be a valid non-zero sha256"):
        ar.register_qualified_adapter(**{**base_kw, "adapter_digest": "0" * 64})  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="is not a normative F10 category"):
        ar.register_qualified_adapter(**{**base_kw, "category": "security/supply-chain"})  # type: ignore[arg-type]
    with pytest.raises(PermissionError, match="No trusted registry signing keys configured"):
        ar.register_qualified_adapter(**{**base_kw, "trusted_keys_path": tmp_path / "none.json"})  # type: ignore[arg-type]
    with pytest.raises(PermissionError, match="signing_private_key"):
        ar.register_qualified_adapter(**{**base_kw, "signing_private_key": None})  # type: ignore[arg-type]
    with pytest.raises(PermissionError, match="not pinned"):
        ar.register_qualified_adapter(**{**base_kw, "signer_key_id": "unknown"})  # type: ignore[arg-type]
    with pytest.raises(PermissionError, match="not pinned"):
        ar.register_qualified_adapter(**{**base_kw, "signer_trust_root": "wrong-root"})  # type: ignore[arg-type]
    with pytest.raises(PermissionError, match="principal_id does not match"):
        ar.register_qualified_adapter(**{**base_kw, "signer_principal_id": "mallory"})  # type: ignore[arg-type]

    # Unauthorized approval
    bad_ctx = {**ap["approval_context"], "valid_signature_ids": []}
    with pytest.raises(ValueError, match="Unauthorized adapter registration:"):
        ar.register_qualified_adapter(**{**base_kw, "approval_context": bad_ctx})  # type: ignore[arg-type]

    # Invalid qualification record
    with pytest.raises(ValueError, match="Invalid qualification record:"):
        ar.register_qualified_adapter(**{**base_kw, "qualification_record": {}})  # type: ignore[arg-type]

    # BLOCKED / DROPPED / L1_ONLY rejected
    for bad_status in ("BLOCKED", "DROPPED", "L1_ONLY"):
        br = copy.deepcopy(rec)
        br.pop("record_digest", None)
        br["qualification_status"] = bad_status
        br["record_digest"] = compute_sha256_json(br)
        with pytest.raises(ValueError, match=f"qualification_status='{bad_status}'"):
            ar.register_qualified_adapter(**{**base_kw, "qualification_record": br})  # type: ignore[arg-type]

    # Record missing a required field cannot promote to QUALIFIED
    incomplete = copy.deepcopy(rec)
    incomplete.pop("record_digest", None)
    incomplete["fallback"] = "UNVERIFIED"
    incomplete["record_digest"] = compute_sha256_json(incomplete)
    with pytest.raises(ValueError, match="Cannot promote qualification record to QUALIFIED:"):
        ar.register_qualified_adapter(**{**base_kw, "qualification_record": incomplete})  # type: ignore[arg-type]

    # Wrong signing private key fails detached Ed25519 verification
    wrong_priv = Ed25519PrivateKey.generate()
    with pytest.raises(PermissionError, match="Detached Ed25519 entry signature verification failed:"):
        ar.register_qualified_adapter(**{**base_kw, "signing_private_key": wrong_priv})  # type: ignore[arg-type]

    # Register into nested non-existent directory & assert exact sorted 2-space LF bytes (kills M0269/M0278/M0280/M0282)
    nested_store = tmp_path / "nested" / "dir" / "reg.json"
    rec_with_reason = copy.deepcopy(rec)
    rec_with_reason["_header"]["reasons"] = ["KEEP_REASON", "PENDING_REVIEWER_REFERENCE"]
    rec_with_reason.pop("record_digest", None)
    rec_with_reason["record_digest"] = compute_sha256_json(rec_with_reason)
    out_nested = ar.register_qualified_adapter(**{**base_kw, "store_path": nested_store, "qualification_record": rec_with_reason})  # type: ignore[arg-type]
    raw_nested = nested_store.read_bytes()
    assert b"\r\n" not in raw_nested and raw_nested.endswith(b"\n")
    expected_nested = json.dumps(json.loads(raw_nested.decode("utf-8")), sort_keys=True, indent=2) + "\n"
    assert raw_nested == expected_nested.encode("utf-8")
    assert out_nested["final_qualification_record"]["_header"]["reasons"] == ["KEEP_REASON"]

    # Exact PermissionError message for unpinned key_id / trust_root (kills M0176, M0177)
    with pytest.raises(PermissionError, match=r"Signer key 'unknown' for root 'r1' is not pinned"):
        ar.register_qualified_adapter(**{**base_kw, "signer_key_id": "unknown"})  # type: ignore[arg-type]
    with pytest.raises(PermissionError, match=r"Signer key 'k1' for root 'wrong-root' is not pinned"):
        ar.register_qualified_adapter(**{**base_kw, "signer_trust_root": "wrong-root"})  # type: ignore[arg-type]

    # Exact ValueError message for unknown category (kills M0154, M0157)
    with pytest.raises(ValueError, match="Category 'totally-unknown' is not a normative F10 category"):
        ar.register_qualified_adapter(**{**base_kw, "category": "totally-unknown"})  # type: ignore[arg-type]

    # Valid registration writes LF-only JSON with 2-space indent & exact final_qualification_record
    out = ar.register_qualified_adapter(**base_kw)  # type: ignore[arg-type]
    raw_bytes = store.read_bytes()
    assert b"\r\n" not in raw_bytes and raw_bytes.endswith(b"\n")
    assert raw_bytes == (json.dumps(json.loads(raw_bytes.decode("utf-8")), sort_keys=True, indent=2) + "\n").encode("utf-8")
    assert b"\n  \"adapters\":" in raw_bytes
    fqr = out["final_qualification_record"]
    assert fqr["qualification_status"] == "QUALIFIED"
    assert "PENDING_REVIEWER_REFERENCE" not in fqr["_header"]["reasons"]
    rv = fqr["reviewer_reference"]
    assert rv["status"] == "VERIFIED"
    assert rv["value"]["set_id"] == "ASET-S2-1"
    assert rv["value"]["approval_id"] == "APR-S2-1"
    assert rv["value"]["principal_id"] == "alice"
    assert rv["value"]["principal_role"] == "security-reviewer"
    assert rv["evidence_ref"]["runner_output_id"] == "approval_record:APR-S2-1"
    assert rv["evidence_ref"]["sha256"] == rv["value"]["approval_set_digest"]

    # Check has_qualified_adapter_for_must & is_adapter_qualified negative twins
    assert ar.is_adapter_qualified("") is False
    assert ar.is_adapter_qualified(123) is False  # type: ignore[arg-type]
    assert ar.has_qualified_adapter_for_must("PD-F1-004", adapter_ref={"adapter_id": "adp1", "adapter_digest": DIG_A, "category": "schema validators"}, store_path=store, trusted_keys_path=kf) == (True, "QUALIFIED")
    assert ar.has_qualified_adapter_for_must("PD-F1-004", adapter_ref={"adapter_id": "adp1", "adapter_digest": DIG_B, "category": "schema validators"}, store_path=store, trusted_keys_path=kf) == (False, "ENGINE_NOT_QUALIFIED")
    assert ar.has_qualified_adapter_for_must("PD-F1-004", adapter_ref={"adapter_id": "adp1", "adapter_digest": DIG_A, "category": "security/supply-chain"}, store_path=store, trusted_keys_path=kf) == (False, "ENGINE_NOT_QUALIFIED")
    assert ar.has_qualified_adapter_for_must("PD-F1-004", adapter_ref={"adapter_id": "adp1", "adapter_digest": DIG_A, "category": "bogus"}, store_path=store, trusted_keys_path=kf) == (False, "ENGINE_NOT_QUALIFIED")
    assert ar.has_qualified_adapter_for_must("PD-F1-004", adapter_ref={"adapter_id": "adp1", "adapter_digest": "0" * 64, "category": "schema validators"}, store_path=store, trusted_keys_path=kf) == (False, "ENGINE_NOT_QUALIFIED")
    assert ar.has_qualified_adapter_for_must("PD-F1-004", adapter_ref=None, store_path=store, trusted_keys_path=kf) == (False, "ENGINE_NOT_QUALIFIED")
    assert ar.has_qualified_adapter_for_must("PD-F1-004", adapter_ref={"adapter_id": "adp1", "adapter_digest": DIG_A, "category": "schema validators"}, store_path=tmp_path / "empty.json", trusted_keys_path=kf) == (False, "ENGINE_NOT_QUALIFIED")
    assert ar.has_qualified_adapter_for_must("NON_EXISTENT_MUST", adapter_ref={"adapter_id": "adp1", "adapter_digest": DIG_A, "category": "schema validators"}, store_path=store, trusted_keys_path=kf) == (False, "ENGINE_NOT_QUALIFIED")
    # Real extension MUST with matching valid adapter_ref still returns ENGINE_NOT_QUALIFIED
    orig_cache = ar._MUST_NEEDS_ENGINE_RAW_CACHE
    try:
        ar._MUST_NEEDS_ENGINE_RAW_CACHE = {"EXT-ONLY": "security/supply-chain", "EXT-KW": "EXTENSION: custom"}
        assert ar._is_extension_must("EXT-ONLY") is True
        assert ar._is_extension_must("EXT-KW") is True
        assert ar.has_qualified_adapter_for_must("EXT-ONLY", adapter_ref={"adapter_id": "adp1", "adapter_digest": DIG_A, "category": "schema validators"}, store_path=store, trusted_keys_path=kf) == (False, "ENGINE_NOT_QUALIFIED")
        assert ar._extract_f10_category_for_must("EXT-ONLY") is None
    finally:
        ar._MUST_NEEDS_ENGINE_RAW_CACHE = orig_cache
    # Real CSV map is non-empty and maps PD-F1-004 (clear cache so load path executes directly!)
    ar._MUST_NEEDS_ENGINE_RAW_CACHE = None
    raw_map = ar._get_must_engine_raw_map()
    assert raw_map and "ANY_DECLARED" in raw_map.get("PD-F1-004", "")


def test_is_adapter_qualified_direct_branches(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = {
        "a1": {"status": "QUALIFIED", "adapter_digest": DIG_A, "category": "schema validators"},
        "a2": {"status": "UNVERIFIED", "adapter_digest": DIG_A, "category": "schema validators"},
    }
    monkeypatch.setattr(ar, "load_qualified_adapters", lambda store_path=None: fake)
    assert ar.is_adapter_qualified("a1") is True
    assert ar.is_adapter_qualified("a2") is False
    assert ar.is_adapter_qualified("a1", adapter_digest=DIG_A, category="schema validators") is True
    assert ar.is_adapter_qualified("a1", adapter_digest=DIG_B) is False
    assert ar.is_adapter_qualified("a1", category="type checkers") is False
    assert ar.is_adapter_qualified("missing") is False


def test_is_extension_must_and_extract_category_missing_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    # _is_valid_digest non-str branch (L89)
    assert ar._is_valid_digest(None) is False
    assert ar._is_valid_digest(123) is False

    # _extract_f10_category_for_must on extension MUST (L64)
    orig_cache = ar._MUST_NEEDS_ENGINE_RAW_CACHE
    orig_root = ar.REPO_ROOT
    try:
        ar._MUST_NEEDS_ENGINE_RAW_CACHE = {"EXT-MUST": "EXTENSION: security/supply-chain"}
        assert ar._is_extension_must("EXT-MUST") is True
        assert ar._extract_f10_category_for_must("EXT-MUST") is None

        # Ensure missing CSV branch returns {} safely without touching global cache permanently.
        ar._MUST_NEEDS_ENGINE_RAW_CACHE = None
        ar.REPO_ROOT = pathlib.Path("/nonexistent-sclass-dir-for-test")
        assert ar._get_must_engine_raw_map() == {}
        assert ar._is_extension_must("PD-F1-004") is False
        assert ar._extract_f10_category_for_must("PD-F1-004") is None
    finally:
        ar._MUST_NEEDS_ENGINE_RAW_CACHE = orig_cache
        ar.REPO_ROOT = orig_root


def test_adapter_registry_unhashable_adapter_id_kills(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Kill tests for adapter_registry M0285, M0290, M0341, M0349 on unhashable non-str adapter_id."""
    fake = {
        "a1": {"status": "QUALIFIED", "adapter_digest": DIG_A, "category": "schema validators"},
    }
    monkeypatch.setattr(ar, "load_qualified_adapters", lambda store_path=None, trusted_keys_path=None: fake)
    # Kills M0285, M0290: non-str unhashable adapter_id must return False, not TypeError
    assert ar.is_adapter_qualified([], store_path=tmp_path / "r.json") is False  # type: ignore[arg-type]
    # Kills M0341, M0349: unhashable adapter_id on ANY_DECLARED MUST must return ENGINE_NOT_QUALIFIED, not TypeError
    assert ar.has_qualified_adapter_for_must(
        "PD-CH2-042",
        adapter_ref={"adapter_id": [], "adapter_digest": DIG_A, "category": "schema validators"},
        store_path=tmp_path / "r.json",
    ) == (False, "ENGINE_NOT_QUALIFIED")
