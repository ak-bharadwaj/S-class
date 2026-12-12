#!/usr/bin/env python3
"""M3 Revert-Mutant Runner for F-01..F-06 and M1 (F2-01).

Re-introduces each vulnerability in an isolated temporary scratch repository copy and
verifies that the targeted permanent probe / W4 guard fails (rc == 1, failed > 0, errors == 0).
Prints EXPECTED_REVERT_MUTANTS upfront.
"""
from __future__ import annotations

import pathlib
import sys
import tempfile
from dataclasses import dataclass
from typing import Dict, Optional, Sequence, Tuple

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.run_hand_mutants_r6 import (  # noqa: E402
    _make_scratch_repo,
    _run_pytest_targets,
    classify_mutated_run,
)


@dataclass(frozen=True)
class ProbeRevertMutant:
    finding_id: str
    probe_id: str
    rel_path: str
    action: str  # "replace" or "create"
    old_text: str
    new_text: str
    test_targets: Tuple[str, ...]
    description: str


PROBE_REVERT_MUTANTS: Tuple[ProbeRevertMutant, ...] = (
    ProbeRevertMutant(
        finding_id="F-01",
        probe_id="S1-5/F01",
        rel_path="src/sclass/product/registry.py",
        action="replace",
        old_text=(
            "    def __init__(\n"
            "        self,\n"
            "        attestation: RegistryAuthorityAttestation,\n"
            "    ) -> None:"
        ),
        new_text=(
            "    def __init__(\n"
            "        self,\n"
            "        attestation: RegistryAuthorityAttestation,\n"
            "        *,\n"
            "        trusted_keys_path: object = None,\n"
            "    ) -> None:\n"
            "        self._injected_keys = trusted_keys_path"
        ),
        test_targets=(
            "tests/remediation/test_probes_s0_s5.py::test_probe_s1_5_authority_self_grant_attacker_trusted_keys_rejected",
        ),
        description="Re-accept caller-supplied trusted_keys_path in RegistryAuthority.__init__",
    ),
    ProbeRevertMutant(
        finding_id="F-02",
        probe_id="F-02",
        rel_path="src/sclass/workspace/mechanisms.py",
        action="replace",
        old_text=(
            'def compute_paths_digest(repo_dir: pathlib.Path, rel_paths: Sequence[str]) -> str:\n'
        ),
        new_text=(
            'def run_bwrap_ro_test_input_isolation(*_a: object, **_kw: object) -> object:\n'
            '    return getattr(_kw.get("boundary"), "_gate_capability", None)\n\n\n'
            'def compute_paths_digest(repo_dir: pathlib.Path, rel_paths: Sequence[str]) -> str:\n'
        ),
        test_targets=(
            "tests/remediation/test_probes_s0_s5.py::test_probe_f02_workspace_mechanisms_no_gate_bypass",
        ),
        description="Re-introduce run_bwrap_ro_test_input_isolation export in sclass.workspace.mechanisms",
    ),
    ProbeRevertMutant(
        finding_id="F-03",
        probe_id="F-03",
        rel_path="src/sclass/workers/kill_matrix.py",
        action="create",
        old_text="",
        new_text='"""Reverted F-03 bypass module."""\nTOKEN = "_BOUNDARY_TEST_TOKEN"\n',
        test_targets=(
            "tests/remediation/test_probes_s0_s5.py::test_probe_f03_workers_no_kill_matrix_or_test_token",
            "tests/remediation/test_w4_no_bypass_symbols.py::test_w4_zero_bypass_symbols_in_src",
        ),
        description="Re-introduce src/sclass/workers/kill_matrix.py with _BOUNDARY_TEST_TOKEN",
    ),
    ProbeRevertMutant(
        finding_id="F-04",
        probe_id="S0-F04",
        rel_path="src/sclass/client.py",
        action="replace",
        old_text=(
            "        if not isinstance(approval_record, S.ApprovalRecord) or not isinstance(\n"
            "            approval_record.signature, S.SignatureBlock\n"
            "        ):\n"
            "            raise PermissionError(\n"
            '                "compile_and_submit_intent requires a signed ApprovalRecord (unsigned SYSTEM submission removed)"\n'
            "            )"
        ),
        new_text="        return None  # F-04 revert: allow unsigned intent submission",
        test_targets=(
            "tests/remediation/test_probes_s0_s5.py::test_probe_s0_extra_unsigned_compile_and_submit_intent_rejected",
        ),
        description="Remove signed ApprovalRecord requirement in SClassClient.compile_and_submit_intent",
    ),
    ProbeRevertMutant(
        finding_id="F-05",
        probe_id="F-05",
        rel_path="src/sclass/client.py",
        action="replace",
        old_text="        # Gate passes its internal capability inside ExecutionGate; caller never accesses internal gate capability",
        new_text="        _leaked_cap = gate._gate_capability  # F-05 revert: expose _gate_capability in client.py",
        test_targets=(
            "tests/remediation/test_probes_s0_s5.py::test_probe_f05_client_no_direct_gate_capability",
            "tests/remediation/test_w4_no_bypass_symbols.py::test_w4_zero_bypass_symbols_in_src",
        ),
        description="Re-introduce gate._gate_capability read inside sclass/client.py",
    ),
    ProbeRevertMutant(
        finding_id="F-06",
        probe_id="F-06",
        rel_path="src/sclass/verification/engine.py",
        action="replace",
        old_text=(
            "        if private_key is None:\n"
            "            raise ValueError(\n"
            '                "MultiEngineVerificationPlane requires an explicit private_key in production; "\n'
            '                "ephemeral key generation is prohibited. Use TestMultiEngineVerificationPlane for test harnesses."\n'
            "            )"
        ),
        new_text="        if private_key is None:\n            private_key = Ed25519PrivateKey.generate()",
        test_targets=(
            "tests/remediation/test_probes_s0_s5.py::test_probe_f06_verifier_plane_requires_explicit_private_key",
        ),
        description="Restore ephemeral Ed25519PrivateKey.generate() fallback in MultiEngineVerificationPlane",
    ),
    ProbeRevertMutant(
        finding_id="M1/F2-01",
        probe_id="S1-3/M1",
        rel_path="src/sclass/product/wire_session_consequential_gate.py",
        action="replace",
        old_text=(
            "            if is_zero_digest(stripped) or (\n"
            '                (stripped.lower().startswith("sha256:") or bool(SHA256_HEX_RE.match(stripped)))\n'
            "                and not is_nonzero_sha256_digest_any(val, lowercase_only=True)\n"
            "            ):"
        ),
        new_text="            if False:  # M1/F2-01 revert: allow zero digest in target_snapshot",
        test_targets=(
            "tests/remediation/test_probes_s0_s5.py::test_probe_s1_3_zero_digest_session_binding",
        ),
        description="Revert M1 zero-digest check on PD-CH7-012 target_snapshot",
    ),
    ProbeRevertMutant(
        finding_id="N1/TD-2-CENTRAL",
        probe_id="N1-CENTRAL-ZERO-DIGEST",
        rel_path="src/sclass/product/registry.py",
        action="replace",
        old_text=(
            "    zero_hit = find_zero_digest_evidence_path(\n"
            "        evidence,\n"
            "        must_id=must_id,\n"
            "        exemptions=load_zero_digest_exemptions_set(),\n"
            "    )\n"
            "    if zero_hit is not None:\n"
            '        return _missing(must_id, f"ZERO_DIGEST_EVIDENCE:{zero_hit}")'
        ),
        new_text="    zero_hit = None  # N1 revert: disable central zero-digest guard in registry.evaluate",
        test_targets=(
            "tests/remediation/test_central_zero_digest_guard.py",
        ),
        description="Disable central find_zero_digest_evidence_path guard in registry.evaluate",
    ),
    ProbeRevertMutant(
        finding_id="C1-a",
        probe_id="C1-STR-SUBCLASS",
        rel_path="src/sclass/product/registry.py",
        action="replace",
        old_text=(
            "    if isinstance(obj, str):\n"
            "        is_zero = is_zero_digest(str.__str__(obj))"
        ),
        new_text=(
            "    if type(obj) is str:\n"
            "        is_zero = is_zero_digest(obj)"
        ),
        test_targets=(
            "tests/remediation/test_central_zero_digest_guard_c1.py::test_c1a_str_subclass_rejected_by_guard_and_evaluate",
        ),
        description="Revert isinstance(obj, str) back to type(obj) is str in find_zero_digest_evidence_path",
    ),
    ProbeRevertMutant(
        finding_id="C1-b",
        probe_id="C1-MAPPING-KEYS",
        rel_path="src/sclass/product/registry.py",
        action="replace",
        old_text=(
            "            key_hit = find_zero_digest_evidence_path(\n"
            '                k, must_id=must_id, exemptions=exemptions, path=f"{sub}#key"\n'
            "            )\n"
            "            if key_hit is not None:\n"
            "                return key_hit"
        ),
        new_text="            key_hit = None  # C1-b revert: skip mapping key scan",
        test_targets=(
            "tests/remediation/test_central_zero_digest_guard_c1.py::test_c1b_mapping_keys_rejected_by_guard_and_evaluate",
            "tests/remediation/test_central_zero_digest_guard_c1.py::test_c1b_top_level_str_subclass_key_and_exemption_on_key",
        ),
        description="Revert mapping key zero-digest scan in find_zero_digest_evidence_path",
    ),
    ProbeRevertMutant(
        finding_id="C1-c",
        probe_id="C1-BYTES-BYTEARRAY",
        rel_path="src/sclass/product/registry.py",
        action="replace",
        old_text=(
            "    elif isinstance(obj, (bytes, bytearray)):\n"
            "        is_zero = _is_zero_bytes_digest(obj)"
        ),
        new_text=(
            "    elif False:\n"
            "        is_zero = False  # C1-c revert: disable bytes/bytearray zero-digest check"
        ),
        test_targets=(
            "tests/remediation/test_central_zero_digest_guard_c1.py::test_c1c_bytes_and_bytearray_zero_digests_rejected",
        ),
        description="Revert bytes/bytearray zero-digest check in find_zero_digest_evidence_path",
    ),
    ProbeRevertMutant(
        finding_id="C1-d",
        probe_id="C1-PHASE-AGGREGATE",
        rel_path="src/sclass/product/registry.py",
        action="replace",
        old_text=(
            "    zero_hit = find_zero_digest_evidence_path(\n"
            "        payload,\n"
            "        must_id=phase_group,\n"
            "        exemptions=load_zero_digest_exemptions_set(),\n"
            "    )\n"
            "    if zero_hit is not None:\n"
            '        return _missing(phase_group, f"ZERO_DIGEST_EVIDENCE:{zero_hit}")'
        ),
        new_text="    zero_hit = None  # C1-d revert: disable zero-digest guard in evaluate_phase_aggregate_gate",
        test_targets=(
            "tests/remediation/test_central_zero_digest_guard_c1.py::test_c1d_phase_aggregate_gate_positive_and_all_c1_variants",
        ),
        description="Disable central find_zero_digest_evidence_path guard in evaluate_phase_aggregate_gate",
    ),
)


def run_probe_revert_mutants(
    mutants: Sequence[ProbeRevertMutant] = PROBE_REVERT_MUTANTS,
) -> Tuple[int, Dict[str, Dict[str, object]]]:
    muts = list(mutants)
    print(f"EXPECTED_REVERT_MUTANTS={len(muts)}")

    for m in muts:
        target = REPO_ROOT / m.rel_path
        if m.action == "replace":
            if not target.is_file():
                print(f"{m.finding_id}: MISSING_TARGET_FILE {m.rel_path}")
                return 1, {}
            cnt = target.read_text(encoding="utf-8").count(m.old_text)
            if cnt != 1:
                print(f"{m.finding_id}: PATTERN_COUNT_{cnt} in {m.rel_path}")
                return 1, {}
        elif m.action == "create" and target.exists():
            print(f"{m.finding_id}: FILE_ALREADY_EXISTS {m.rel_path}")
            return 1, {}

    results: Dict[str, Dict[str, object]] = {}
    with tempfile.TemporaryDirectory(prefix="sclass_probe_mut_") as td:
        scratch = _make_scratch_repo(pathlib.Path(td))
        baseline_files = sorted({t.split("::", 1)[0] for m in muts for t in m.test_targets})
        for bf in baseline_files:
            rc, passed, failed, errors, out = _run_pytest_targets(scratch, (bf,))
            print(f"BASELINE {bf}: rc={rc} passed={passed} failed={failed} errors={errors}")
            if rc != 0 or passed <= 0 or failed != 0 or errors != 0:
                print(f"INVALID_BASELINE on {bf}:\n{out}")
                return 1, {}

        killed = 0
        survived = 0
        invalid = 0
        for m in muts:
            tfile = scratch / m.rel_path
            orig: Optional[str] = None
            if m.action == "replace":
                orig = tfile.read_text(encoding="utf-8")
                tfile.write_text(orig.replace(m.old_text, m.new_text, 1), encoding="utf-8")
            else:
                tfile.parent.mkdir(parents=True, exist_ok=True)
                tfile.write_text(m.new_text, encoding="utf-8")
            try:
                rc, passed, failed, errors, out = _run_pytest_targets(scratch, m.test_targets)
            finally:
                if m.action == "replace" and orig is not None:
                    tfile.write_text(orig, encoding="utf-8")
                elif m.action == "create" and tfile.exists():
                    tfile.unlink()
            status = classify_mutated_run(rc=rc, passed=passed, failed=failed, errors=errors)
            if status == "KILLED":
                killed += 1
            elif status == "SURVIVED":
                survived += 1
            else:
                invalid += 1
            results[m.finding_id] = {
                "finding_id": m.finding_id,
                "probe_id": m.probe_id,
                "status": status,
                "rc": rc,
                "passed": passed,
                "failed": failed,
                "errors": errors,
            }
            print(
                f"{m.finding_id} | {m.probe_id} | {status} | rc={rc} passed={passed} failed={failed} errors={errors}"
            )
            if status != "KILLED":
                print(out)

    print(
        f"PROBE_MUTANT_SUMMARY | Total={len(muts)} | Killed={killed} | Survived={survived} | Invalid={invalid} | InvalidBaseline=0"
    )
    ok = killed == len(muts) and survived == 0 and invalid == 0
    return (0 if ok else 1), results


def main() -> int:
    rc, _ = run_probe_revert_mutants()
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
