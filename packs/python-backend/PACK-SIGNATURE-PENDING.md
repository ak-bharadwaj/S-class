# Pack Signature Pending (OWNER-DECISION I)

Production signing of `packs/python-backend/pack.json` is **BLOCKED_ON_OWNER** (key custody).
Per rules L11, L32, B7-R3, B7-R11, and B7-R12:
- `signature` is intentionally omitted from the tracked `pack.json` (no placeholder string).
- `trust_tier` is `"CANDIDATE"` (Appendix A enum).
- In production mode (empty `product/knowledge/TRUSTED-PUBLISHERS.json`), this pack evaluates honestly as `CANDIDATE` / `signature_missing` -> `MISSING`.
- Rehearsal tests sign a temporary copy using `tests/helpers/block7_packs.py` (ephemeral keys outside repo tree).
