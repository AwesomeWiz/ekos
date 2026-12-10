# M1 acceptance checklist

**Standalone evaluator complete for the approved research scope. Full M1 and AT01 remain open.** Production sign-offs, real adapters and the independent comparison still need verification.

| Criterion | Status | Evidence or remaining requirement |
| --- | --- | --- |
| Semantic research contracts defined | **Passed** | M1.3-01 through M1.3-08 accepted for controlled research with synthetic mappings and the M1.4 conditions. [Decision register](m1-semantic-decisions.md) |
| Four standalone exact evaluators and typed query contracts | **Passed** | `service_owners`, `open_high_priority`, `count_open_high_priority` and `issue_resolvers` v1 execute against the certified in-memory input contracts. The standard-library-only smoke test executed all four. [Evaluator contract](m1-exact-evaluator.md) |
| Hand-labeled evaluator cases passed | **Passed** | All 33 issue cases passed, with 38 List/Count evaluations and 14 resolver evaluations. Status, rows, count, complete witness/source keys and available snapshot/mapping metadata were compared. Existing ownership fixture checks passed. [Ownership cases](../tests/test_adapter_contracts.py) · [Issue cases](../tests/test_issue_fixtures.py) |
| Deterministic correctness properties | **Passed** for tested standalone scope | 106 tests passed, including ACL non-interference, permutation/duplicate invariance, mapping replay, complete witness products, temporal reclosure and tenant/installation isolation. [Issue properties](../tests/test_issue_properties.py) |
| Production source mappings approved | **Pending** | Source owners and the team must approve stable identities, workflows, priority schemes, verified event sources and coverage. Current mappings are synthetic. |
| Temporal store adapter integrated | **Pending** | Arnold’s atomic issue and lifecycle ledger, mapping replay, scope coverage, and join/provenance reads. |
| Authorization adapter integrated | **Pending** | Antony’s production fact and provenance ACLs, policy pinning and dispatch revalidation. |
| Independent oracle agreement established | **Pending** | Alen’s independent four-template differential run, including additional randomized and adversarial inputs. |
| AT01 fully passed | **Open** | Fixture agreement supports the standalone implementation. Production adapter certification and the independent oracle run remain required. |
| Documented mathematical assumptions and complexity | **Passed** | [Four-template correctness and complexity argument](m1-exact-evaluator.md#mathematical-interpretation). |
| Existing backend regression suite | **Passed** | 166 tests passed with one Starlette/httpx deprecation warning. |
| Reproducible baseline configuration | **Passed** for source and regression configuration | Git object, sources, observed packages and run commands are recorded. Live-model artifact pins and a frozen cross-system corpus are pending for comparative experiments. [Research records](reproducibility.md) |
| Phase 1 authorization safe for production exposure | **Failed** | The legacy knowledge route has no app authentication or tenant-scoped retrieval. Remove, isolate or secure it before production integration. [Security handoff](phase1-security-handoff.md) |

Finish the production approval and adapter work and demonstrate AT01 before declaring M1 complete.
