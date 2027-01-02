# Master Product Design Erratum — R35 (PROPOSED FOR OWNER-MERGE, Block 7)

- **Status**: `OWNER-MERGE` (product-layer extension; frozen Master and Appendix A schema file remain untouched)
- **Rulings**: `B7-R1`, `B7-R11`, `B7-R12`
- **Summary**:
  1. `src/sclass/product/schemas/knowledge_pack_manifest.json` (Appendix A) stays byte-identical.
  2. `src/sclass/product/schemas/knowledge_pack_manifest_v1_ext.json` adds:
     - `capabilities` (required, array of strings) per Master §6.1 prose and `PD-CH6-007`.
     - `supported_stack_ids` (optional, array of strings).
     - `created_at` (optional, string, informational).
     - `declared_floors` (optional, object mapping floor name -> non-negative integer) for monotonic non-widening lint (`PD-CH6-010`).
     - `signature` optional at parse time ONLY in this extended schema so unsigned packs load and receive verdict `signature_missing` (never `valid`).
     - `evidence_digest` (optional at base parse time, required on built packs via `tools/b7_build_pack.py`): canonical SHA-256 over sorted `(relpath, sha256(raw_bytes))` of every file in the pack directory except `pack.json`, `content/**`, and `PACK-SIGNATURE-PENDING.md` (B7-R15).
