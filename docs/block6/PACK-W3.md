# Block 6 Phase Pack — W3 (P5–P7, WI-220)

Generated from `tools/b6_musts_grounding.csv` and `sclass.product.check_registry.get_registry()`.

- **Engines / fallback**: pytest, coverage.py, mypy (no fallback -> MISSING), ExecutionGate bwrap worker; no mutation adapter in PASS 1 (D3+ -> MISSING).
- **Host enforcement**: VS Code over stdio MCP (`--expose-v1-tools`); E0/E1 outside worker boundary, E2 inside ExecutionGate bwrap worker.
- **Process-source content**: Reference only (L20). Zero engine qualification grants in repo (L21).

## MUSTs (18)

| MUST | Class | Needs Engine | Gaming Fixture |
| --- | --- | --- | --- |
| `PD-CH2-033` | M | N (mechanical/structural gate; class M) | `CH2-T33/CH2-FT33` (master:L10195; dual) |
| `PD-CH2-034` | E | Y (F10 category `contract testers`) | `CH2-T47/CH2-FT47` (master:L10309); `CH2-FT34a` (master:L10733); `CH2-FT34b` (master:L10741); `CH2-FT34c` (master:L10748); `CH2-FT34d` (master:L10755) |
| `PD-CH2-035` | M/E | N (kernel-internal evaluator; WI-014 tab | `CH2-T35/CH2-FT35` (master:L10212) |
| `PD-CH2-036` | E | Y (F10 category `contract testers`) | `CH2-T36/CH2-FT36` (master:L10219) |
| `PD-CH2-037` | M | N (mechanical/structural gate; class M) | `CH2-T37/CH2-FT37` (master:L10226) |
| `PD-CH2-038` | M | N (mechanical/structural gate; class M) | `CH2-T38/CH2-FT38` (master:L10233) |
| `PD-CH2-039` | E | Y (`repository-intelligence / symbol res | NOT FOUND (no gaming fixture in Appendix F) |
| `PD-CH2-040` | M | N (mechanical/structural gate; class M) | `CH2-T40/CH2-FT40` (master:L10251) |
| `PD-CH2-041` | M | N (mechanical/structural gate; class M) | `CH2-T41/CH2-FT41` (master:L10258) |
| `PD-CH2-042` | E | Y (F10 category `ANY_DECLARED`) | `CH2-T42/CH2-FT42` (master:L10266) |
| `PD-CH2-043` | M/E | N (kernel-internal evaluator; WI-014 tab | `CH2-T43/CH2-FT43` (master:L10274) |
| `PD-CH2-044` | M | N (mechanical/structural gate; class M) | `CH2-T44/CH2-FT44` (master:L10282) |
| `PD-CH2-045` | M/E/J | N (kernel-internal evaluator; WI-014 tab | `CH2-T45/CH2-FT45` (master:L10290) |
| `PD-CH2-046` | M/E | N (kernel-internal evaluator; WI-014 tab | `CH2-T46/CH2-FT46` (master:L10299) |
| `PD-CH2-047` | E | Y (F10 category `contract testers`) | `CH2-T47/CH2-FT47` (master:L10309) |
| `PD-CH2-048` | M | N (mechanical/structural gate; class M) | `CH2-T48/CH2-FT48` (master:L10317) |
| `PD-CH2-050` | M/E | N (kernel-internal evaluator; WI-014 tab | `CH2-T50/CH2-FT50` (master:L10326) |
| `PD-CH4-002` | M/E | Y (F10 category `ANY_DECLARED`) | `CH4-T2` (master:L10449) |

## Sub-checks (20)

| Phase | Check ID | Class | Check Name | Failure Route |
| --- | --- | --- | --- | --- |
| P5 | `fc7f8a842652f83229cf297b7d4f31af31d7a5963d748817ba4cbef1ee44ffcd` | M | P5-FIRST | block implementation; redesign P5 |
| P5 | `ea04d9d4ab45d68cacd60276328f2e15dbe341c852b110172c2b8ad082523633` | M | P5-INPUT-BINDING | re-design; weakening route |
| P5 | `829dd8ccba49385d1798988176c78a9373f312852bead3b3b193788fd6f09620` | E | P5-RED-VALID | no red credit; repair P5 |
| P5 | `e534bebab3ef724590d835bf16d5cec0928beb0bff4e745f3f41c46b5112d485` | M/E | P5-RED-NA | MISSING; return to P5 |
| P5 | `6cfb7c63da5dcda59d56b2d3b13e0adb1e870963569f8a914c3b077b9743c3ed` | M/E | P5-SPEC | repair P5 or J |
| P5 | `f48050658f09773c81396b09e7f28aabd181fa42ed66242e1d284288e623f1b1` | E | P5-ADAPTER | MISSING/replace adapter |
| P6 | `33047b3f48fc009dc884e7e57a897f0a3e3ef2fd2f14ccfdc1ce21ed7549fc62` | M | P6-EXECUTION-AUTH | deny launched-worker write |
| P6 | `92d4460ef08b692166237ee3ee9a4ff644e59d43d5c3f3050558c6ec6e37a22a` | M | P6-SCOPE | stop/replan P4 |
| P6 | `47c3c6e96b312864a9f888d0c925c884cffda76e3601a9eb50e7ed7dcf87889e` | M | P6-TESTS-FROZEN | F1/F2 weakening route; blocked without bound approval |
| P6 | `48d7debfafe2d24f3da78ac6a3e3c6c29f07915c8ab262ede43dd6732068637d` | E | P6-CLAIMS | relevant PD-F7 rule; MISSING |
| P6 | `17db9a1b7c3ed12181be8d421014c8970df7aa588ce1237fb7d0ce6f589660f7` | M/E | P6-HOST-NATIVE | contain, preserve evidence, BLOCKED |
| P6 | `de65afc3acebc74217c918fee574a7381aae5a867e56af53e6bbc8f200abc2f8` | M/E | P6-DELTA-AUTH | deny/block; no product assertion accepted |
| P7 | `c252d299236eab6ab454282567a816d266d5a31367565586ea2bef78629389ba` | M | P7-EVIDENCE-IDENTITY | discard/rerun |
| P7 | `e3aa042ab1718a53c529a027d9607bcde3cec0265d55a06b286e3ce422408f2b` | E | P7-TEST-MATCH | reject; changed input returns P5/F1/F2 |
| P7 | `899de40d0f286c1d8aabe94c9ea0decf3df0ee60d7f4a5275b0fbc98dfd32916` | E | P7-ADAPTER | MISSING, replace/qualify adapter |
| P7 | `63325cd74c34dbac2b496b2d7f2510bb11a66a2780e38eaf4be37c9c6b7d6e44` | M/E | P7-ENFORCEMENT-MODE | reject dishonest claim; BLOCKED |
| P7 | `eb0b867f63b3e54082650637773c305aa76e2bfb6d948e59e6f08579b982c537` | M/E | P7-INDEPENDENCE | gather independent evidence or BLOCKED |
| P7 | `3605ec16636e6db0054fb1182eb6fcc1e5cb7f6082b07e0702e9451db8621494` | M | P7-FRESHNESS | invalidate/reverify |
| P7 | `33ab2804fbb49ff9f987a6630e44082f3a3033eeb8946df1b2de76e2e897b7bb` | M/E/J | P7-CLOSURE | MISSING/BLOCKED; P8 repair |
| P7 | `0d826485c09e629ee3a57f55f14e57cdfc1aeb0500e8390bac6cbed5800e8b8e` | E | P7-NONVACUITY | suite repair/J review |
