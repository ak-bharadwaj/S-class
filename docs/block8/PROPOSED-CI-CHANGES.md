# Proposed CI & Protected-Path Changes (For Ak — Builder Never Edits `.github/` or Hash-Listed Governance Files)

## 1. DEBT-28 — Kernel Byte Gate in CI (`tools/gates/gate_kernel_bytes.py`)
`tools/gates/gate_kernel_bytes.py` now derives `BASELINE_HASHES` directly from `governance/TRUST-ANCHORS.json` (current runtime hash `c408bbcc147145657f9686ec35831cc7f8e6c14c235f9442396919c1b17fd5f7`), removing the stale H1b literal `629eae9d...`. A CI-runnable pytest check now lives in `tests/block8/test_8a_real_path.py::test_debt28_gate_kernel_bytes_matches_trust_anchors`.

**Proposed `.github/workflows/ci.yml` step (for Ak to add if desired):**
```yaml
      - name: Gate 3 Kernel Byte Integrity (DEBT-28)
        run: python tools/gates/gate_kernel_bytes.py
```

**Consumers of stale H1b sub-row hashes (`629eae9d...` / `5f839cda...`) — left untouched per CL D3:**
- `governance/BASELINE-HASHES.txt` (lines 33, 35, 100, 105, 148, 153) — historical accepted-errata sub-rows.
  - Consumed by: `tests/guards/test_baseline_hashes_guard.py`, `tests/guards/test_frozen_integrity_guard.py`, `tests/guards/test_trust_anchor_hostile.py`, `tools/baseline_hashes.py`, `tools/gates/gate_trust_anchor.py`, `.github/workflows/ci.yml:411`.
- `docs/KERNEL-CHANGES.md` (lines 474, 544, 545) — historical H1b changelog entries (line 21 already holds `c408bbcc...`).
- `tools/baseline_hashes.py` (lines 526, 617) — generator reproducing the historical sub-rows.

Proposed action for Ak (if desired): leave historical H1b audit rows intact as provenance, or regenerate `BASELINE-HASHES.txt` alongside `tools/baseline_hashes.py` in a dedicated owner commit.

## 2. Proposed Block 8 Linux Performance Baseline Job (PR 8c, placeholder — completed in 8c)
(Added in PR 8c.)
