# EGM Advisory Review Pack — Provenance & Licence Record (`SD-03`)

## Source & Pinning
- **Pack directory**: `packs/egm-review/`
- **Upstream repository**: `https://github.com/google/elephant-goldfish-model`
- **Pinned commit SHA**: `0997679a1cc3cfe09206160a85f9379f47101053`
- **Licence**: `Apache-2.0` (`packs/egm-review/upstream/LICENSE` + `packs/egm-review/upstream/NOTICE`)
- **Manifest**: `packs/egm-review/MANIFEST.json`

## Trust & Qualification Status
- **Trust level**: `L1 advisory` (untrusted claim; **never** gate authority).
- **Qualification status**: `UNQUALIFIED` (has not passed F10 adapter qualification).
- **Scope**: Advisory design-review prompts for workflow phases P2–P4; findings are recorded as advisory notes only (e.g., `run_p9(..., advisory_notes=...)`).
- **Deferred engines**: `Semgrep` and `pr-agent` remain deferred per the WI-014 engine memo (CL ruling `SD-03` Option B).

## Verified File SHA-256 Checksums
Every file listed in `packs/egm-review/MANIFEST.json` was re-hashed on Linux and matched (`ALL_OK: True`):

| File (under `packs/egm-review/`) | SHA-256 | Status |
|---|---|---|
| `upstream/LICENSE` | `cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30` | `MATCH` |
| `upstream/NOTICE` | `91c0c0496dde711395f08ae48fa266a2c4d5c604e04ba2f3b556743134974e1a` | `MATCH` |
| `upstream/agents/comprehension.md` | `974f4972f717dc7b102a9b1407b3a625749149f2ae905727241e919f43cc3fa5` | `MATCH` |
| `upstream/agents/design_critic.md` | `cee6294735ce2bd4fea19245852b6eb07cbe8ede7e72a4bfc829f586e4a39d0f` | `MATCH` |
| `upstream/agents/implementation_readiness.md` | `1f6aa61cfe7cb86dc94943ab3b3fd339e5baba533937198fd10edb06dfa64e8f` | `MATCH` |
| `upstream/agents/synthesizer.md` | `44d1288c03ec829acafd8af0226ce1d0603f4cf04e9f8438b5b36a451be8f8b6` | `MATCH` |
| `upstream/agents/zoom_out.md` | `adc9d7b7db4c304866e61d5e5e446502231abe188ce64656939305e07ae7995f` | `MATCH` |
