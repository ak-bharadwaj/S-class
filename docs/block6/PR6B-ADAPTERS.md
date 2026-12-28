# Block 6 PR 6b — Engine Adapters, Records, and Non-PyPI Checksums

## Record Storage (`records_b6/` vs `records/`)
- Block 3's frozen T6 qualification records live in `product/qualification/records/` and are digest-pinned by `tests/block3/test_t6_factory_records.py`.
- Block 6's freshly captured 16-field records (10 engines, `reviewer_reference="UNVERIFIED"`) live in **`product/qualification/records_b6/`** so Block 3's pinned digests remain completely untouched.
- Tracked `product/qualification/qualified_adapters.json` remains `{"adapters": {}}` (L21).

## Non-PyPI Binary Release Checksum Manifests
- **`ripgrep` (`16.0.0`, Unlicense, `repository-intelligence`)**: release asset SHA-256 digests captured live in `product/qualification/facts/ripgrep/facts.json` and `product/qualification/locks/ripgrep.txt` (includes `ripgrep-16.0.0-x86_64-unknown-linux-gnu.tar.gz` and `.sha256`).
- **`gitleaks` (`v8.30.1`, MIT, `security/supply-chain`, optional L1)**: release asset SHA-256 digests captured live in `product/qualification/facts/gitleaks/facts.json` and `product/qualification/locks/gitleaks.txt` (includes `gitleaks_8.30.1_linux_x64.tar.gz` and `gitleaks_8.30.1_checksums.txt`).

## Dual Adapter Entrypoints & Oracles
- Every Block 6 adapter (`src/sclass/qualification/adapters/*_adapter_v1.py`) exposes:
  - `handle_request_text(raw_request)` — strict protocol-v1 JSON envelope parser (rejects duplicate keys, NaN/Infinity, wrong protocol version, invalid identity digests).
  - `execute_in_sandbox(work_dir, ..., require_sandbox=True)` — runs the engine inside real `bubblewrap` (`b6_common.execute_engine_in_bwrap`) with `--unshare-net`, `--unshare-pid`, `--tmpfs /tmp` (preserving `/tmp` venv `sys.prefix` read-only), and returns `MISSING` on missing binary, timeout, crash, missing output file, or malformed output. Exit code alone never decides.
- Matching independent pure oracles live in `src/sclass/qualification/adapters/*_reference.py` and are verified differentially (A2) in `tests/block6/test_6b_conformance.py`.
