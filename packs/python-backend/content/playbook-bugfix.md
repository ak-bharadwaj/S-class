# Python Backend Bug Fix Playbook (Appendix B.2)

Guidance only — checklist content has no authority; every item resolves to an S-Class-owned check in `content/checks.json`.
Does not define phases, loops, retries, or state.

- Add issue/reproduction inputs.
- Capture a pre-change intended-failure test (or explicit work-type rule).
- Identify expected behavior and regression boundary.
- Validate failure class from adapter structured result.
- Implement smallest authorized delta.
- Rerun full bound test-input-set identity at P7.
- Keep unresolved root cause/hypothesis visible.
- Every claim that a test ran must resolve to an adapter receipt.
