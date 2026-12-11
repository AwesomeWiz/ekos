# M1 acceptance checklist

**Standalone evaluator complete for the approved research scope. Full M1 and AT01 remain open.** Production sign-offs, real adapters and the independent comparison still need verification.

| Criterion | Status | Evidence or remaining requirement |
| --- | --- | --- |
| Semantic research contracts defined | **Passed** | M1.3-01 through M1.3-08 accepted for controlled research with synthetic mappings and the M1.4 conditions. [Decision register](m1-semantic-decisions.md) |
| Four standalone exact evaluators and typed query contracts | **Passed** | `service_owners`, `open_high_priority`, `count_open_high_priority` and `issue_resolvers` v1 execute against the certified in-memory input contracts. The standard-library-only smoke test executed all four. [Evaluator contract](m1-exact-evaluator.md) |
| Hand-labeled evaluator cases passed | **Passed** | All 33 issue cases passed, with 38 List/Count evaluations and 14 resolver evaluations. Status, rows, count, complete witness/source keys and available snapshot/mapping metadata were compared. Existing ownership fixture checks passed. [Ownership cases](../tests/test_adapter_contracts.py) · [Issue cases](../tests/test_issue_fixtures.py) |
| Deterministic correctness properties | **Passed** for tested standalone scope | M1.5 research suite returned 111 passed and 4 external integration skips, including the original correctness properties and the new harness checks. [Issue properties](../tests/test_issue_properties.py) · [Harness checks](../tests/test_at01_integration.py) |
| Synthetic AT01 fresh integration lane | **Passed** | 94 checkpoint comparisons, including 31 replay comparisons for inserts, moves, deletion, correction, expiry boundary, ACL changes and a newly filled join. This executes fresh evaluations against fixture labels. [Evidence](m1-5-at01-readiness.md) |
| Production source mappings approved | **Pending** | Source owners and the team must approve stable identities, workflows, priority schemes, verified event sources and coverage. Current mappings are synthetic. |
| Temporal store adapter integrated | **Blocked** | Both real-store lanes skipped. Arnold’s atomic ledger, mapping replay, scope coverage and join/provenance reads were unavailable in the fetched refs. |
| Authorization adapter integrated | **Blocked** | Both real-policy lanes skipped. Antony’s pinned production fact/provenance ACL adapter and dispatch revalidation remain due. |
| Independent oracle agreement established | **Blocked** | The independent-oracle lane skipped. Alen’s independent four-template differential run, including additional randomized and adversarial inputs, remains due. |
| AT01 fully passed | **Open** | Fixture agreement supports the standalone implementation. Production adapter certification and the independent oracle run remain required. |
| Documented mathematical assumptions and complexity | **Passed** | [Four-template correctness and complexity argument](m1-exact-evaluator.md#mathematical-interpretation). |
| Existing backend regression suite | **Passed** | 166 tests passed with one Starlette/httpx deprecation warning. |
| Reproducible baseline configuration | **Passed** for source and regression configuration | Git object, sources, observed packages and run commands are recorded. Live-model artifact pins and a frozen cross-system corpus are pending for comparative experiments. [Research records](reproducibility.md) |
| Phase 1 authorization safe for production exposure | **Failed** | The legacy knowledge route has no app authentication or tenant-scoped retrieval. Remove, isolate or secure it before production integration. [Security handoff](phase1-security-handoff.md) |

Finish the production approval and adapter work and demonstrate AT01 before declaring M1 complete.

[Approval status](m1-5-approval-register.md) · [Fetched refs and executed matrix](m1-5-at01-readiness.md) · [Transaction and policy proposals](m1-5-transaction-and-policy.md)
