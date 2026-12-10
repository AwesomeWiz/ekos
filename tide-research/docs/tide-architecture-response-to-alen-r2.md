# Draft response to Alen and the AEKOS Phase 2 team

Hi Alen and team,

I reviewed r2 at `01c79be` against the shared specs and the current M1.4 implementation. I agree with the standalone `tide-research/` boundary, the independent oracle separate from B0, and the split where Alen generates logical guards and witnesses and Arnold owns matching, persistence and atomic installation. Abhishikth remains responsible for shared semantic types. Antony remains responsible for ACL semantics and authorized dispatch.

The standalone evaluator now supports all four v1 templates with synthetic mappings, and 106 TIDE tests pass. That gives us a concrete registry and fixtures for D1. I propose using them to agree the interchange format, with Alen writing the parser, ACL evaluation and oracle independently. For source onboarding, we still need approved native IDs, workflow/priority profiles, explicit resolution-event attribution and authorized scope coverage.

The main amendments are to pass a common pinned read context explicitly, separate data and policy epochs and coverage in evidence records, and have the store reject stale bundle installation atomically. A3 should revalidate current authorization at dispatch. Alen’s evidence construction, Arnold’s storage and Antony’s resolver can then depend on the same contracts without importing one another’s implementations. The formal B1 tag choice stays open. `3273f1d` and the tested `8bf84f9` have identical backend, frontend and Docker trees.

I suggest we first agree the M1 registry, fixture format and snapshot/policy contracts. Arnold can verify the ledger and reachable coverage, Antony can verify pinned policies and review the oracle ACL, and Alen can run the independent four-template comparison. The four of us should sign incompatible type changes, production source policies and the baseline/release reference. We still need separate agreement on guard key semantics, expiry, atomic install, role reconciliation and budget controls before guarded execution starts.

[Full decision review](tide-architecture-review-r2.md) · [Proposed shared contracts](tide-shared-contracts-proposed-v1.md)
