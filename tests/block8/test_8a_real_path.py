"""Block 8 PR 8a real-path tests (DEBT-28, 29, 30, 31, 32, 33, 35, 36, 38, 39)."""
from __future__ import annotations

import csv
import hashlib
import json
import pathlib
import subprocess
import sys

from sclass.adapters.vscode import VSCodeAdapter
from sclass.knowledge.decisions import (
    append_decision_record,
    decision_head_signature_path,
    verify_decision_log_signatures,
)
from sclass.knowledge.manifest import load_pack_manifest
from sclass.knowledge.projection import scan_repo_purity, verify_projection_purity
from sclass.knowledge.provenance import DEFAULT_LICENSE_POLICY_PATH, verify_pack_provenance_and_license
from sclass.product.f8_step_pack import compile_step_pack
from sclass.version import PRODUCT_VERSION
from tests.helpers.block8_assurance import generate_ephemeral_ed25519

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
PACK_DIR = REPO_ROOT / "packs" / "python-backend"


def test_debt28_gate_kernel_bytes_matches_trust_anchors() -> None:
    """8a-1: gate_kernel_bytes.py derives hashes from TRUST-ANCHORS.json (no stale H1b literal)."""
    gkb_src = (REPO_ROOT / "tools" / "gates" / "gate_kernel_bytes.py").read_text(encoding="utf-8")
    assert "629eae9d7c52be865dbc66a72f9359b5732bddfc90055464fa2ccfadabe6526a" not in gkb_src
    assert "TRUST-ANCHORS.json" in gkb_src
    res = subprocess.run(
        [sys.executable, str(REPO_ROOT / "tools" / "gates" / "gate_kernel_bytes.py")],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, res.stdout + res.stderr
    assert "Gate 3 Result: PASS" in res.stdout
    assert "c408bbcc14714565" in res.stdout


def test_debt29_38_39_ledger_rows() -> None:
    """8a-0: DEBT-29 closed with evidence; DEBT-38 and DEBT-39 present."""
    rows = {r["debt_id"]: r for r in csv.DictReader((REPO_ROOT / "product" / "DEBT-LEDGER.csv").open(encoding="utf-8"))}
    assert rows["DEBT-29"]["status"] == "CLOSED"
    assert "DEBT-38" in rows and rows["DEBT-38"]["status"] == "OPEN"
    assert "DEBT-39" in rows and rows["DEBT-39"]["status"] == "OPEN"


def test_debt30_vscode_version_and_guidetask_consistency(tmp_path: pathlib.Path) -> None:
    """8a-2: VS Code adapter uses PRODUCT_VERSION; extension.js implements every declared command."""
    adapter = VSCodeAdapter(tmp_path)
    paths = adapter.install_configuration()
    settings = json.loads(paths["settings"].read_text(encoding="utf-8"))
    assert settings["sclass.version"] == PRODUCT_VERSION

    pkg = json.loads((REPO_ROOT / "editors" / "vscode" / "package.json").read_text(encoding="utf-8"))
    ext_js = (REPO_ROOT / "editors" / "vscode" / "extension.js").read_text(encoding="utf-8")
    for cmd in pkg["contributes"]["commands"]:
        cid = cmd["command"]
        assert f"registerCommand('{cid}'" in ext_js, f"Missing command handler: {cid}"

    # SB-10 aliases removed -> real sha256 digest emitted
    p1 = compile_step_pack("P5", "TASK-10", "SB-10", ["SK-1", "SK-2"], 4096)
    p4 = compile_step_pack("P5", "TASK-10", "SB-10", ["SK-1"], 4096)
    assert p1.step_pack_digest.startswith("sha256:") and len(p1.step_pack_digest) == 71
    assert p4.step_pack_digest.startswith("sha256:") and len(p4.step_pack_digest) == 71
    assert p1.step_pack_digest != p4.step_pack_digest


def test_debt31_no_placeholder_payload_in_src() -> None:
    """8a-3: build_approval_context_payload moved out of src/ into tests/helpers/."""
    for p in (REPO_ROOT / "src").rglob("*.py"):
        assert "def build_approval_context_payload" not in p.read_text(encoding="utf-8"), p
    from tests.helpers.f10_approval_payload import build_approval_context_payload

    payload = build_approval_context_payload(
        requester_principal_id="dev",
        approver_principal_id="lead",
        adapter_digest="sha256:" + "b" * 64,
    )
    assert "approval_set" in payload and "approval_context" in payload


def test_debt32_36_purity_scan_catches_hidden_mutation(tmp_path: pathlib.Path) -> None:
    """8a-4: repo-wide AST purity scan passes on live repo and catches hidden mutations."""
    assert scan_repo_purity(REPO_ROOT) == []
    is_proj, has_sm = verify_projection_purity(repo_root=REPO_ROOT)
    assert is_proj is True and has_sm is False

    # Mutated file with hidden transition method must fail
    bad_mod = tmp_path / "hidden_state.py"
    bad_mod.write_text(
        "class Sneaky:\n"
        "    def activate(self, pack):\n"
        "        self.state = 'ACTIVE'\n",
        encoding="utf-8",
    )
    is_proj_bad, has_sm_bad = verify_projection_purity(module_path=bad_mod)
    assert is_proj_bad is False and has_sm_bad is True

    # Mutated repo copy with module-level pack_state dict must fail
    fake_src = tmp_path / "src" / "sclass" / "knowledge"
    fake_src.mkdir(parents=True)
    (fake_src / "sneaky_global.py").write_text("_pack_state_cache = {}\n", encoding="utf-8")
    hits = scan_repo_purity(tmp_path)
    assert any("mutable_pack_state_global" in h for h in hits), hits


def test_debt33_decision_log_signed_and_unsigned_verification(tmp_path: pathlib.Path) -> None:
    """8a-5: unsigned production mode is explicit signed=False; signed head rejects forgery/truncation/wrong key."""
    # Unsigned log (production mode)
    u_log = tmp_path / "unsigned" / "decisions.jsonl"
    append_decision_record(
        u_log,
        action="ACTIVATE",
        pack_id="p1",
        version="1.0.0",
        manifest_bytes_digest="sha256:" + "1" * 64,
        content_digest="sha256:" + "2" * 64,
        evidence_digest="sha256:" + "3" * 64,
        kernel_version="6.0.1",
        stack_id="python-backend",
        authority_bundle_digest="sha256:" + "4" * 64,
    )
    u_res = verify_decision_log_signatures(u_log)
    assert u_res["valid"] is True and u_res["signed"] is False and u_res["record_count"] == 1

    # Signed log with ephemeral key
    key_id, sign_fn, pub_bytes = generate_ephemeral_ed25519("b8-test-key")
    _, _, wrong_pub = generate_ephemeral_ed25519("b8-wrong-key")
    s_log = tmp_path / "signed" / "decisions.jsonl"
    for i in (1, 2):
        append_decision_record(
            s_log,
            action="ACTIVATE",
            pack_id="p1",
            version=f"1.0.{i}",
            manifest_bytes_digest="sha256:" + str(i) * 64,
            content_digest="sha256:" + "2" * 64,
            evidence_digest="sha256:" + "3" * 64,
            kernel_version="6.0.1",
            stack_id="python-backend",
            authority_bundle_digest="sha256:" + "4" * 64,
            signer=sign_fn,
            signer_key_id=key_id,
        )
    ok_res = verify_decision_log_signatures(s_log, trusted_keys={key_id: pub_bytes})
    assert ok_res["valid"] is True and ok_res["signed"] is True and ok_res["record_count"] == 2

    # Wrong key rejected
    wk_res = verify_decision_log_signatures(s_log, trusted_keys={key_id: wrong_pub})
    assert wk_res["valid"] is False and "signature_invalid" in wk_res["reasons"][0]

    # Truncated tail rejected
    trunc_log = tmp_path / "trunc" / "decisions.jsonl"
    trunc_log.parent.mkdir(parents=True)
    lines = s_log.read_text(encoding="utf-8").splitlines()
    trunc_log.write_text(lines[0] + "\n", encoding="utf-8")
    decision_head_signature_path(trunc_log).write_text(
        decision_head_signature_path(s_log).read_text(encoding="utf-8"), encoding="utf-8"
    )
    tr_res = verify_decision_log_signatures(trunc_log, trusted_keys={key_id: pub_bytes})
    assert tr_res["valid"] is False and "count_mismatch" in tr_res["reasons"][0]

    # Forged chain rejected
    forged_log = tmp_path / "forged" / "decisions.jsonl"
    forged_log.parent.mkdir(parents=True)
    rec0 = json.loads(lines[0])
    rec0["pack_id"] = "evil"
    forged_log.write_text(json.dumps(rec0, sort_keys=True) + "\n" + lines[1] + "\n", encoding="utf-8")
    decision_head_signature_path(forged_log).write_text(
        decision_head_signature_path(s_log).read_text(encoding="utf-8"), encoding="utf-8"
    )
    fg_res = verify_decision_log_signatures(forged_log, trusted_keys={key_id: pub_bytes})
    assert fg_res["valid"] is False


def test_debt35_spdx_one_byte_tamper_rejected(tmp_path: pathlib.Path) -> None:
    """8a-6: LICENSE-POLICY.json pins all 6 canonical SPDX texts; 1-byte edit fails PD-CH6-011."""
    pol = json.loads(DEFAULT_LICENSE_POLICY_PATH.read_text(encoding="utf-8"))
    pinned = pol["spdx_text_sha256"]
    assert set(pol["allowed_spdx"]) == set(pinned.keys())
    prov = json.loads((REPO_ROOT / pol["spdx_provenance_file"]).read_text(encoding="utf-8"))
    for spdx_id, exp_dig in pinned.items():
        fpath = REPO_ROOT / prov["licenses"][spdx_id]["file"]
        actual = "sha256:" + hashlib.sha256(fpath.read_bytes()).hexdigest()
        assert actual == exp_dig, spdx_id

    # Live python-backend pack passes with canonical Apache-2.0 text
    loaded = load_pack_manifest(PACK_DIR)
    ok = verify_pack_provenance_and_license(loaded)
    assert ok.license_verified is True, ok.reasons

    # 1-byte edit to LICENSE (even with matching self-attested license.json) MUST fail!
    tampered = tmp_path / "pack_tampered"
    import shutil
    shutil.copytree(PACK_DIR, tampered)
    orig = (tampered / "LICENSE").read_bytes()
    mod = orig + b" "
    (tampered / "LICENSE").write_bytes(mod)
    (tampered / "provenance" / "license.json").write_text(
        json.dumps({"license_id": "Apache-2.0", "license_sha256": "sha256:" + hashlib.sha256(mod).hexdigest()}),
        encoding="utf-8",
    )
    bad = verify_pack_provenance_and_license(load_pack_manifest(tampered))
    assert bad.license_verified is False
    assert any("license_spdx_text_digest_mismatch" in r for r in bad.reasons), bad.reasons
