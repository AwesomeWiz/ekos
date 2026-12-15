# Antony's Phase 2 authorization and release readiness

15 December 2026 · antony-phase-2 · Internal integration candidate

## Decision

The four-template **fresh** path now has durable authorization and recipient-bound release on one SQLite ledger. **Zero production guarded hits.** Alen's production A1 package and document pilot were absent from the published refs inspected. No production install, repair, model handoff, HTTP route, streaming, deployment or external write agent was enabled. Guarded AT01, formal M1, production exposure and A4 remain blocked.

The [approval register](../tide-research/docs/m1-5-approval-register.md) records research approval for standalone semantics and synthetic mappings. The [closure candidate](../tide-research/docs/shared-contract-closure.md) is a handoff. Arnold's [latest section 10](https://github.com/AwesomeWiz/ekos/blob/d04d7e877dc3354a6d8da2bc3d94cd3ac21c90dc/tide-research/docs/phase2-closure-arnold.md) records C-17 rows 5 and 6 as approved in Antony's review and amendments to 1–4, 7 and 8. This report claims no additional sign-off. P-14 and P-17 remain open. Keep all four provisional C-09 guard families.

## Baseline and publication record

| Input | Revision or use |
|---|---|
| Antony start | edc2fca2b57f89f1fede0f3a510061a21dcdd5a1 |
| Integration | 6fbac888da671e3535b29e716212ff568d08255a · D4.3 subtree, closure tests, frozen attributes and real GET/POST checks |
| Abhishikth | bedaa516ccafba82da81fdf4261acfa72d186566 |
| Alen | 01c79be002482911584753aad4b7839f8724b19b and independent oracle 74378ffb45f91ba9e4a52a88b96526e906f4d46f |
| Arnold | 9e21c5030573ae20c8bb4d114d9bf0ca8a088d1a then 241cc718b0408101d5f5ccf0dfd3319d769511f2 and d04d7e877dc3354a6d8da2bc3d94cd3ac21c90dc · selected projection, VT coverage, event reconciliation, authority, restore, release and tests |
| Local milestones | 48d166c2130fc26369dfa951a34966b561e5f0c8 · 3695a684a2aa6c1b7e46e772939c896f124ef553 · 78972fe84e2c892e129073d40704a876dc6345d5 |

The final claim API supersedes the intermediate begin_dispatch implementation. Both 0006 migrations are additive and independent. Ledger migration keys use the entire file stem. Run migrations through 0007 before admission. Frozen input blobs, expectations, historical benchmarks and CI definitions are unchanged from Antony's start.

## Authorization and proof boundary

* **C-06/C-08 v2.** In tide-research/tide/certified_acl.py a trusted synchronizer publishes one effective tenant snapshot through Maintenance's policy journal, outbox and writer transaction. Capture the full predecessor before fetching. Event identity includes both lineages, publisher and upstream lineage. Equal retries return the earlier receipt, conflicting retries fail and stale replacements roll back. Content recurrence never revives a pin. Policy-only rotation advances tenant epochs. Restore rotates both lineages, dirties evidence and voids pending releases. Neither permits reads until certified republication.
* The publisher must supply verified local users mapped to unique source accounts, tenant memberships and effective grants/denies after provider inheritance expansion. It must update on deletion, membership loss, connector removal and authority outage. No permissions inferred from a connector account. The existing cursor digest supplements the complete certified journal. A legacy observation alone cannot certify reads.
* **Proposed C-08 amendment.** Require the exact declared query scopes even for empty results. Allow only one unambiguous resource and source-version binding. Within complete current coverage an applicable deny wins, otherwise a grant allows and absence denies. An expired, unknown, unavailable, incomplete or multiply owned relevant binding is indeterminate. Withhold on any such candidate, including a denied fact with an unknown supporting resource. Disjoint outages may be ignored only with independent certified domains. This may over-withhold broad resolver reads. Vote on complete+complete overlap, complete+expired overlap and deny+unknown before relaxing.
* **C-14 proposal.** Compare complete compact sorted UTF-8 JSON under a3-fixed-1. Preserve case, tenant, principal, effective scopes, publisher, upstream and durable authority lineages, data lineage, template/version, typed parameters, mapping revision/digest and selector kind. Represent fixed selectors as UTC microseconds and committed epoch. Validate the physical snapshot, actual point, policy digest/epoch, data, mapping and coverage generations and deadlines separately. The durable generation here is the policy epoch. Resolver-local counters cannot authorize release.
* **A3.** guarded.fresh takes a trusted authenticated principal, scopes, typed query, point, mapping, lease and request ID. It reads the SQLite certified view, checks the policy fence, validates candidate provenance and runs B0. It visits all row alternatives including count evidence and every ordered four-atom resolver path. It matches native fact and source versions and requires every supporting resource. Only security.seal's public projection becomes bytes. The private native proof stays in the pending record and the internal result for verification. assess_candidate checks A2 freshness and detects missing or different proofs. Even equality cannot establish A1 guard or compiler completeness. No candidate is installed or returned as a hit.
* **Temporal proposal.** Enforce half-open certificate and coverage deadlines. NOW requires a trusted next-change bound covering absent future inclusions, exclusions, joins and coverage transitions. LATEST additionally requires the same committed head at evaluation, seal and claim. Fixed history still requires current policy. Never infer a bound from positive witnesses alone. The lease is an internal trusted input. A production boundary generator remains outstanding.

## C-17 ordering and recovery

1. Seal freezes bytes and checks the current fence, policy authority, ACL observations and proof binding inside BEGIN IMMEDIATE. The commit makes the seal durable. The decision key binds the full fence, authority, request/proof digest and response SHA-256. Attempt IDs distinguish a new evaluation after void. Deadline is capped at 30 seconds and by every supplied lease.
2. guarded.authorized_claim requires the authenticated recipient. ReleaseStore.claim reconstructs the exact binding and rechecks the journal, scope, resources, generations, lineage, deadline and bytes inside a second writer transaction. The committed exclusive claim authorizes handoff. A generic callback cannot independently authorize an A3 release. Every tenant policy change invalidates unclaimed output. The fresh path conservatively rejects even unrelated tenant data changes.
3. Send only claim.payload. Complete with the original claim token after acknowledgement. A model needs a separate authorized handoff. No network operation runs in the database transaction. A change after claim cannot recall disclosed bytes. There is no exactly-once guarantee.
4. A crash before commit leaves no seal. A sealed A3 item waits for an authenticated recipient. A lost dispatch or missing acknowledgement is ambiguous. Recover only abandoned claims after a suitable lease or quiescence, void, reevaluate and reseal. Generic recovery cannot redeliver A3. Completion, void and restore clear pending proof and payload columns. This is logical deletion, with no secure-erasure claim for backups or WAL. Public status exposes only ID and coarse state.

## Document boundary

document_access.document accepts a trusted current catalog entry, dimensions and complete immutable bytes. Compare tenant, source, parent and derivative, revision, extraction, both hashes, representation kind, page, coordinate system, rectangle and text offsets. Require the exact certified locator domain and both resource grants even for original files. Verify the whole representation before slicing a half-open range. Preview cache hits must repeat authorization and claim. Publish revision withdrawal through the same authority before replacing a catalog entry. No locator handle is returned. Tests use synthetic files and a page image. Live extraction, catalog synchronization and serving remain gated.

## Verification at e5df1eeade17528825245f9cd208a3856bd95e2b

Disposable export, no live credentials, separate SQLite databases. Counts overlap across focused and full runs.

| Command and environment | Observed |
|---|---|
| Baseline pytest on secure resolver, connectors, team and integrity | 46 passed |
| backend · Python 3.14.3 · disposable POSTGRES_URL pointing to SQLite · python -m pytest -q -rs -p no:cacheprovider tests | 175 passed, two warnings, zero failed |
| tide-research · Python 3.14.3 · PYTHONPATH=tests python -m pytest -q -p no:cacheprovider tests/test_guarded_release.py tests/test_release.py tests/test_closure_a2.py tests/test_certification_vt.py | 106 passed during integration, included again in the expanded run |
| tide-research · python.org 3.13.2 · PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python verify_team.py --all | 720 passed, zero failed, two optional live-model probes skipped. Separate oracle suite 3,241 passed, zero failed |
| Strict fresh AT01 within verify_team | All five lanes 94/94 each. Includes synthetic and SQLite stores, synthetic and real policy adapters and independent comparison |
| Hosted frontend workflow · Node 24 and Python 3.12 · npm ci --no-audit --no-fund, npm run build, disposable demo API and npm test | Local dependencies unavailable. Check the [branch runs](https://github.com/AwesomeWiz/ekos/actions?query=branch%3Aantony-phase-2) for the publication SHA. Hosted outcomes are reported separately after push |

The expanded run includes seven frozen hash checks, ABA, rollback, delayed dispatch, rotation and restore, controlled provider inputs, document substitution, clock-only transitions and multiprocess races on one SQLite file. The two-worker recipient test and Arnold's eight-worker probe exercise independent processes. Crash tests simulate interrupted state transitions. No power-loss, multi-host, live enterprise ACL, live-model or real document delivery claim.

Independent neutral policy replay uses four templates × twelve states. Raw rules and memberships go to an isolated oracle process. In the sealed comparison, 36 fresh results matched including native alternatives and versions at the unchanged sealed head. Twelve unavailable states withheld. No production A1 attempts, failed installations, retention bypasses or guarded hits. A separate damaged candidate test detects missing alternatives, incomplete proof and invalidation. A2 install tests use controlled drafts. Those results cannot establish joint A1 completeness.

## Dependency and acceptance matrix

| Owner and contract | Existing evidence and proposed requirement | Awaiting verification and gate |
|---|---|---|
| Abhishikth, Antony and source owners · C-08 v2, registry | Fixture-backed effective ACL, explicit query and version domains. Approve overlap, atom precedence, trusted publisher authentication, user mapping and inheritance expansion | Live account deletion, inherited denial and disjoint outage replay. Production ACL and exposure blocked |
| Alen · A1-M0, A1-M1, C-09 | Publish compile(bound_query, certified_view, policy_pin, native_B0_result, limits) returning complete draft or typed refusal. Include all ordered paths, resources, negative guards, compiler revision, bounds and next-change proof | Four-template install, hit, revoke, alternate witness, new grant, absent partner, insertion, expiry, overflow and rejudge at seal. Guarded research and production blocked |
| Abhishikth and all four · C-14, P-14, P-17 | Approve canonical encoding and selector allocation, registry semantics and contradiction ordering. No three-guard optimization | Joint differential replay and formal acceptance blocked |
| Arnold and Antony · C-16/C-17 | SQLite claim and lineage adapter verified. Agree full binding migration, lease, clock, claim abandonment, receiver and multi-host writer protocol | Joint A1 installation through A2, cross-host failover, delayed delivery and model-input authorization. Distributed production blocked |
| Alen and Antony · document pilot | Publish immutable catalog interface and transactionally ordered withdrawal plus signed-off coordinate and offset semantics | Real text, thumbnail, page, file and range replay under revision and ACL changes. Pilot exposure blocked |

Antony's follow-up is to wire approved A1 types into candidate validation, independently judge real hits, integrate the trusted publisher and catalog, and validate the approved deployment protocol. Keep application restrictions and non-streaming behavior until these gates close. The publication commit adds this report to the tested code revision. See [branch history](https://github.com/AwesomeWiz/ekos/commits/antony-phase-2/) for the final documentation SHA.
