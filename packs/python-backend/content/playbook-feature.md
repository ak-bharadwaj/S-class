# Python Backend Feature Playbook (Appendix B.1)

Guidance only — checklist content has no authority; every item resolves to an S-Class-owned check in `content/checks.json`.
Does not define phases, loops, retries, or state.

- P0: confirm work-type Decision/profile/target and classify data/external effects.
- P1: pin Python, package manager, lockfile, framework and repository-index completeness.
- P2: define requirement, acceptance examples including negative/error cases, non-goals and rollback need.
- P3: bind typed model/API/DB design Decision where a design choice is necessary.
- P4: split bounded tasks, declare dependency/write sets, assign verifier for every obligation.
- P5: commit test-input set first; validate test red reason through qualified adapter; add contract/property/type/schema checks as applicable.
- P6: use authorized scope only; keep P5 input set frozen; ClaimRecord `type` fields and references follow F7; never report native writes as prevented.
- P7: rerun same test/input/environment digests; validate type/schema/contract/property adapters; meet F4 independence and freshness; D3+ mutation result is calibration only.
- P8: classify failure from structured receipt and use frozen RetryBudget; stop on no progress/exhaustion.
- P9: reviewer examines diff, test-input changes, claims, dependency and open findings; unresolved mandatory finding blocks.
- P10: use kernel ReleaseEvaluation and rollback binding; delivery summary is not authority.
- P11: monitor regression/security/dependency/stale-evidence signals; any change proposes P0 intake.
