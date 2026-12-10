"""Repo-wide zero-digest / zero-signature placeholder guard for src/sclass (WI-120)."""
from __future__ import annotations

import hashlib
import pathlib
import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
SRC_SCLASS_ROOT = REPO_ROOT / "src" / "sclass"

ZERO_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("zero_dig_ident", re.compile(r"\bzero_dig\b")),
    ("hex_zero_repeat", re.compile(r"""['"]0['"]\s*\*\s*64""")),
    ("hex_64_zeros", re.compile(r"0{64}")),
    ("bytes_zero_64", re.compile(r"""b['"]\\x00['"]\s*\*\s*64""")),
)


@dataclass(frozen=True)
class AllowlistEntry:
    """Reviewed allowlist entry requiring classification, quote/justification, and file hash."""

    rel_path: str
    classification: str  # "REJECTION-CHECK" | "JUSTIFIED-WITH-QUOTE"
    justification: str
    quoted_code: str
    file_sha256: str


@dataclass(frozen=True)
class ZeroDigestFinding:
    """Zero-digest pattern scan result."""

    rel_path: str
    line_number: int
    pattern_name: str
    line_text: str
    status: str  # "ALLOWLISTED" | "VIOLATION"
    classification: str = ""
    reason: str = ""


# Reviewed allowlist: ONLY rejection checks and explicitly justified non-production placeholders.
ZERO_DIGEST_ALLOWLIST: Tuple[AllowlistEntry, ...] = (
    AllowlistEntry(
        rel_path="src/sclass/reference_impl/worker.py",
        classification="REJECTION-CHECK",
        justification="Rejects zero-digest request_content_digest and target_snapshot_digest fail-closed.",
        quoted_code='if not req_content_digest or req_content_digest == Digest("sha256:" + "0" * 64):',
        file_sha256="933a96e53c74e374cebbf09db204e6589bce949e752e85650c02502979047f4f",
    ),
    AllowlistEntry(
        rel_path="src/sclass/reference_impl/worker.py",
        classification="REJECTION-CHECK",
        justification="Rejects zero-digest target_digest fail-closed before executing patch step.",
        quoted_code='if not target_digest or target_digest == Digest("sha256:" + "0" * 64):',
        file_sha256="933a96e53c74e374cebbf09db204e6589bce949e752e85650c02502979047f4f",
    ),
    AllowlistEntry(
        rel_path="src/sclass/client.py",
        classification="REJECTION-CHECK",
        justification="Path-2 non-zero digest gate rejects any canonical digest composed exclusively of '0'.",
        quoted_code='return any(ch != "0" for ch in hex_part)',
        file_sha256="8579875d4553de21e614e268ed3c0f58a7d480098869b02e6319adc9f4533276",
    ),
    AllowlistEntry(
        rel_path="src/sclass/config/canonical.py",
        classification="REJECTION-CHECK",
        justification="Canonical SHA-256 hex validator rejects all-zero 64-hex strings when allow_zero=False.",
        quoted_code='if not allow_zero and cleaned == "0" * 64:',
        file_sha256="b6b7731c0b1aa0a2bdf5d51a8cec91606d1a47ad9fc1376eb37de14cbc748722",
    ),
    AllowlistEntry(
        rel_path="src/sclass/config/canonical.py",
        classification="REJECTION-CHECK",
        justification="Canonical SHA-256 digest validator rejects all-zero 64-hex digests when allow_zero=False.",
        quoted_code='if not allow_zero and m.group(1) == "0" * 64:',
        file_sha256="b6b7731c0b1aa0a2bdf5d51a8cec91606d1a47ad9fc1376eb37de14cbc748722",
    ),
    AllowlistEntry(
        rel_path="src/sclass/config/canonical.py",
        classification="REJECTION-CHECK",
        justification="Canonical zero-digest detector identifies 64-zero placeholders for rejection checks.",
        quoted_code='return cleaned == "0" * 64 or cleaned == "sha256:" + "0" * 64',
        file_sha256="b6b7731c0b1aa0a2bdf5d51a8cec91606d1a47ad9fc1376eb37de14cbc748722",
    ),
    AllowlistEntry(
        rel_path="src/sclass/qualification/sandbox_runner.py",
        classification="REJECTION-CHECK",
        justification="Sandbox runner rejects all-zero SHA-256 digests in binary/expected hash validation.",
        quoted_code='== "0" * 64',
        file_sha256="d3fa1efad1066706dac123b25fcf1a6f55f66889710d033119175d7a45db91fe",
    ),
    AllowlistEntry(
        rel_path="src/sclass/qualification/adapter_registry.py",
        classification="REJECTION-CHECK",
        justification="Adapter registry digest validator explicitly rejects all-zero 64-hex digests.",
        quoted_code='return bool(_SHA256_HEX_RE.match(cleaned)) and cleaned != "0" * 64',
        file_sha256="c7440e42d1a2891f54f49e4dd8721108deba72c44bde3d755ac9fec73e7b3d36",
    ),
    AllowlistEntry(
        rel_path="src/sclass/qualification/facts.py",
        classification="REJECTION-CHECK",
        justification="Facts collector explicitly rejects all-zero commit sha256 digests.",
        quoted_code='if cand64 != "0" * 64:',
        file_sha256="8d2406db1c68c3c71cd6fe8edc3c4f2e0563399b195212fdac842fdb91e848ec",
    ),
    AllowlistEntry(
        rel_path="src/sclass/product/adapter_qualification_contract.py",
        classification="REJECTION-CHECK",
        justification="Contract validator rejects all-zero 64-hex adapter digest identifiers.",
        quoted_code='ident.strip() == "0" * 64',
        file_sha256="f0a4bb909c2ec62a751284c6de3b533ff29a2f6430e1c0e1cf210f02b482efd7",
    ),
)


def _lf_sha256(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def scan_zero_digests(
    root: pathlib.Path = SRC_SCLASS_ROOT,
    *,
    repo_root: pathlib.Path = REPO_ROOT,
) -> List[ZeroDigestFinding]:
    """Scan all Python files under root against ZERO_PATTERNS and validate against ZERO_DIGEST_ALLOWLIST."""
    allow_by_path: Dict[str, List[AllowlistEntry]] = {}
    for entry in ZERO_DIGEST_ALLOWLIST:
        allow_by_path.setdefault(entry.rel_path, []).append(entry)

    findings: List[ZeroDigestFinding] = []
    if not root.exists():
        return findings

    for py_path in sorted(root.rglob("*.py")):
        # Exclude the guard module's own pattern definitions/allowlist
        if py_path.resolve() == pathlib.Path(__file__).resolve():
            continue
        rel = py_path.relative_to(repo_root).as_posix()
        file_hash: Optional[str] = None
        lines = py_path.read_text(encoding="utf-8").splitlines()
        for idx, line in enumerate(lines, start=1):
            stripped = line.strip()
            for pname, pat in ZERO_PATTERNS:
                if not pat.search(line):
                    continue
                if file_hash is None:
                    file_hash = _lf_sha256(py_path)
                matched: Optional[AllowlistEntry] = None
                for entry in allow_by_path.get(rel, ()):
                    if entry.quoted_code in line:
                        matched = entry
                        break
                if matched is None:
                    findings.append(
                        ZeroDigestFinding(
                            rel_path=rel,
                            line_number=idx,
                            pattern_name=pname,
                            line_text=stripped,
                            status="VIOLATION",
                            reason="Unallowlisted zero-digest / zero-signature placeholder pattern",
                        )
                    )
                elif matched.file_sha256 != file_hash:
                    findings.append(
                        ZeroDigestFinding(
                            rel_path=rel,
                            line_number=idx,
                            pattern_name=pname,
                            line_text=stripped,
                            status="VIOLATION",
                            classification=matched.classification,
                            reason=f"Allowlisted file SHA-256 mismatch: expected {matched.file_sha256}, got {file_hash}",
                        )
                    )
                elif not matched.justification.strip():
                    findings.append(
                        ZeroDigestFinding(
                            rel_path=rel,
                            line_number=idx,
                            pattern_name=pname,
                            line_text=stripped,
                            status="VIOLATION",
                            reason="Allowlist entry missing justification",
                        )
                    )
                else:
                    findings.append(
                        ZeroDigestFinding(
                            rel_path=rel,
                            line_number=idx,
                            pattern_name=pname,
                            line_text=stripped,
                            status="ALLOWLISTED",
                            classification=matched.classification,
                            reason=matched.justification,
                        )
                    )
                break
    return findings


def verify_zero_digest_guard(
    root: pathlib.Path = SRC_SCLASS_ROOT,
    *,
    repo_root: pathlib.Path = REPO_ROOT,
) -> Tuple[bool, List[ZeroDigestFinding]]:
    """Return (ok, findings) where ok is True iff zero VIOLATION findings exist."""
    findings = scan_zero_digests(root, repo_root=repo_root)
    violations = [f for f in findings if f.status != "ALLOWLISTED"]
    return len(violations) == 0, findings
