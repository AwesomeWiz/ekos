# AEKOS Phase 2 — Durable fresh-query integration and acceptance
20 December 2026 — controlled development milestone

## 1. Baseline and scope

Fetched origin before implementation. The new local branch feature/abhishikth-durable-fresh-integration starts exactly at the published canonical-source-identity commit. No contributor branch was merged wholesale. No commits or pushes for this milestone. The separate untracked architecture-readiness audit is preserved outside the proposed inventory.

| Remote ref | Verified full commit SHA |
|---|---|
| phase-2-integration | 6fbac888da671e3535b29e716212ff568d08255a |
| feature/abhishikth-canonical-source-identity | 5db9798f76c13863cc8790417384bfebe8da1b0e |
| phase-2-arnold | fb2bc0a7f7b93ca5462d1b47ac880721893b6836 |
| antony-phase-2 | cc75c5ceefce29170761b698ed3e03836128a3e5 |
| feature/alen-production-a1 | 32b7b686864a2c889c3bd6d6a91c9eaa1511cb09 |
| feature/alen-independent-tide-oracle | 74378ffb45f91ba9e4a52a88b96526e906f4d46f |

The preceding architecture audit and canonical-identity report, shared-contract-closure.md, Arnold's phase2-closure-arnold.md, Antony's antony-guarded-a3-readiness.md, and Alen's r2 review package inform the integration. All ten files in Alen's MANIFEST-r2.sha256 matched the blobs at the verified r2 commit. The r2 README and §12 record 30 unresolved top-level rows, including K-1 and its eight sub-decisions. §11 gates installation. No decision vote or approval is inferred from the package. P-14, P-17, C-14 and production source mapping remain open.

## 2. Selected compatible component inventory

Arnold's latest temporal store uses the same frozen B0 models, template binder and evaluator. Antony's tip has the same temporal reader and extends Arnold's release layer with certified ACL binding and recipient claims. Comparing both tips showed the C-17 implementation differences in release.py, maintenance.py and ops.py and Antony's additive 0006_release_binding migration. Preserving Arnold's later tests and connector/projection adaptations avoids regressing the new VT and lineage schema while adopting Antony's recipient-bound implementation. Source blobs were copied explicitly from the pinned refs, preserving their contents, except the narrowly scoped internal refactor of guarded.py described below.

| Owner | Selected files and justification |
|---|---|
| Arnold | tide/store.py; tide/connectors/core.py and jira.py; tide/graph.py and projection.py. The read view, frontier, effective/observed facts, gap and move reporting, and projection lineage behavior depend on the new schema. The graph reader remains outside the fresh exact path. |
| Arnold | migrations/ledger/0005_releases_and_projection_lineage.sql, 0006_vt_certificates_and_event_completeness.sql, 0007_release_authority_and_claims.sql. Establish release journal, VT coverage and history, separate policy lineage, exclusive claims and recovery. |
| Arnold | tests/test_certification_vt.py, test_closure_a2.py, test_graph.py, test_projection.py, test_projection_neo4j_live.py. Retain verified Temporal/VT, connector, graph and projection regressions. |
| Antony | tide/maintenance.py, ops.py, release.py, certified_acl.py, guarded.py, document_access.py; migrations/ledger/0006_release_binding.sql. C-17 journal, certified policy CAS, authority reconstruction, recipient validation and document tests. Document access remains an internal teammate boundary. |
| Antony | tests/release_claim_probe.py, test_release.py, test_guarded_release.py. Preserve the actual release and authorization regression suite, including independent replay, multiprocess claims and recovery. |
| Abhishikth | intelligence/durable_fresh.py, backend/services/fresh_query_service.py, tests/test_durable_fresh.py and backend/tests/test_durable_fresh_service.py. The new controlled application bridge, scope/source mapping and tests. |

The migrations use full unique file stems for journal identity. The two 0006 prefixes coexist. test_additive_upgrade_from_baseline_ledger creates the actual original 0001–0004 SQL schema with synthetic historical fact, coverage, commit and lineage rows, opens it using the new Ledger, verifies the original snapshot and lineage, checks all eight applied migration identities, and verifies the newly minted independent policy lineage. No existing workspace database was migrated.

## 3. Contract compatibility and limits

| Contract | Implemented controlled boundary | Unresolved production decision |
|---|---|---|
| C-01–03 | Existing bind_query, SnapshotPoint, EntityId and MappingIdentity; fixed explicit VT and TT; no prompt-derived parameters | Native source equivalence and provider mapping ownership; A1 r2 shared identity and typed codec |
| C-04–05 | SqliteSnapshotReader/SqliteIssueSnapshotReader.snapshot_and_fence read facts, coverage, mapping, snapshot identity and data fence from one SQLite view. Valid and transaction time semantics remain in the original B0 evaluator | Registry certification of complete provider history/moves, mapping authority, explicit template coverage and approved NOW/LATEST selectors |
| C-06/08 | Certificate, EffectiveACL, publish and acquire bind actual durable policy journal, publisher/upstream lineage, committed epoch, account coverage, source revision and resource. Reject relevant indeterminate coverage; authorized B0 decides visible evidence | Production provider inheritance, overlap interpretation, query-domain scope/resource-universe composition and certified publisher |
| C-07 | Original evaluator and complete native witnesses remain authoritative. R8 verifies exact binding and witness dependencies. The release proof includes the full native result; shared public projection retains source IDs/versions | Approval of outward complete witness schema and distinction of visible conflict versus insufficiency |
| C-09–14 | Original four guard families preserved (project_id=P, project_id=<unscoped>, @time_basis=observed and issue.*); no production install, reusable evidence or A4; existing internal a3-fixed-1 release proof key only | A1-M0 r2 K-1 and all dependent decisions, source dependency representation, distinct evidence identity and completeness |
| C-16–17 | Actual shared SQLite writer, policy/data lineage, immutable sealed bytes and recipient-bound exclusive claim; no parallel release implementation | Multi-host writer protocol, authenticated receiver acknowledgement, live ACL synchronizer, external model delivery |
| P-14/P-17 | Exact B0 and existing failure precedence unchanged, current controlled authority preflight withholds indeterminate reads. R8 can classify unavailable and insufficient separately, with conflict as an existing internal runtime failure category | Both divergent interpretations preserved. No new normative B0 CONFLICT outcome, alternative oracle expectation or precedence declared |

Fresh execution is compatible within these fixed, controlled conditions. Production A1-M0 proposals are unnecessary for this private fresh-only path and remain gated. The existing research A2 install/reusable functions and test fixtures are retained as imported upstream, with zero calls to them from the new adapter.

## 4. Temporal and authorization execution

The existing team entry point tide/guarded.py:155 fresh retains its signature and behavior. Its original preparation, evaluation and sealing are split into three private helpers at :105, :133, :139. This lets R8 run the very same prepared view before sealing. _FreshRead is frozen and its fact index is read-only. Additional identity checks before sealing compare native query, point, snapshot, authorization and mapping to that prepared read. Shared B0 evaluation, proof encoding, release sealing and public response projection are otherwise unchanged.

The temporal reader returns matching facts and certified history from one snapshot and fence. _prepare_fresh acquires actual CertifiedPin from the current durable policy journal and requires the same data fence and exact declared domain certificate scopes, plus expected mapping identity. Every candidate source revision has exactly one matching owned certificate and resource binding. Missing, expired, incomplete, ambiguous or indeterminate authority withholds. B0 applies existing policy and visibility before grouping, joins, contradictions or counts. A certified deny omits those facts from evaluation; denied alternative witness citations are withheld. An indeterminate relevant candidate may conservatively withhold the whole query, including one that would otherwise be denied, as in Antony's implementation. No change to the unresolved overlap or P-17 interpretation.

The _CertifiedSession in intelligence/durable_fresh.py reacquires the committed pin during R8 policy checks, epoch checks and execution fences. It checks the pinned deadline, exact fence, current application admission and every requested fact dependency against actual certified resource authority. The R8 scope consists of currently allowed resources in the certified domains, and the original unfiltered candidate universe is passed to B0 under its authorization callback. Missing data coverage is a typed insufficient result only under an otherwise valid read. Invalid future epoch, wrong mapping, changed coverage, authority withdrawal and stale fences yield unavailable. Exact zero/empty can be released with certified coverage and explicit complete authority. No authorization is inferred from an empty result or connector registration.

The adapter accepts fixed VT and TT points and a trusted fixture coverage expiry. It does not select NOW or LATEST on behalf of a caller. The supplied mapping is an expectation checked against the ledger. Data and authorization lineages are distinct. Expiry is also validated inside the shared release transaction and claim. Historical points are evaluated under current certified authorization. Existing temporal source connectors do not create certified history from the current application graph.

## 5. R8 exact execution and C-17

intelligence/durable_fresh.py uses the existing R8 Exact/Lane/Ports/execute path in controlled-fixture mode. _CertifiedFresh registers exactly one Route.FRESH strategy in the existing adaptive Planner. It calls the same _evaluate_fresh helper and B0, with no model, semantic retrieval, graph/vector, agent writes or validated reuse strategy. Planner checks typed answer kind, authorization context, native snapshot, point and mapping. R8 checks resource/epoch/fence again on admission and its internal handoff. The trusted strategy's native result remains private and must be the same accepted object before sealing. A nonexact result cannot create a release receipt. Existing R8 budgets bound scheduler work and cooperating steps; they are not a hard interruptible SQL/B0 memory or wall-time guarantee.

Sequence for an authenticated internal caller:

1. Bind a FreshRequest to an authenticated principal, controlled source catalog, fixed VT/TT and exact query domain.
2. Obtain the certified temporal view, fence and current ACL pin through the teammate interfaces.
3. Execute the four frozen B0 templates using R8's bounded fresh strategy.
4. Recheck the pin and seal only the accepted exact native result via the shared guarded._seal_fresh function. The release proof contains full native witnesses, version and binding metadata. tide/security.py's existing public projection serializes rows or exact count plus source/version citations. No unapproved outward evidence bundle schema is introduced.
5. Return PendingFresh to the trusted internal caller, carrying typed diagnostic status and a private receipt ID. It contains no answer bytes. An exact-empty classification is internal, and must not be sent as a public status before authorized claim.
6. The same authenticated recipient requests claim. authorized_claim calls ReleaseStore.claim(recipient=...). Successful claim returns an exclusive claim token and exact response bytes. Delivery hides the claim in repr. Acknowledge only once the authenticated receiver confirms receipt.
7. The trusted recovery operator can call the actual ReleaseStore.recover. A3 sealed receipts wait for authenticated recipient. Unacknowledged abandoned claims are ambiguous, and the default recovery voids them without resending. Use an appropriate lease or quiescent restart before abandonment, then evaluate and seal a new attempt. No automatic redelivery or public status route is enabled.

The C-17 release linearization point is the commit of the exclusive claim in the shared ledger writer transaction at release.py:325. Seal at :226 freezes response bytes and rechecks the fence and authority inside its own serialized write. The claim rechecks current policy epoch, both lineages, certification binding, byte digest, expiry, proof and recipient before committing; competing SQLite writers are serialized. Transport occurs after this point, so a later revocation cannot recall delivered bytes. Acknowledgement at :352 clears stored proof/payload on completion. Recovery at :403 distinguishes ambiguous sends and waiting sealed receipts. The ledger stores private response bytes until dispatch/void; no secure erasure of backups/WAL, power-loss experiment or multi-host guarantee.

Application account admission is an additional current FastAPI database check before the fresh run, throughout R8 and before the claim. A local application-role or session update does not itself advance the separate certified ledger policy epoch. Its check-to-claim window therefore remains outside the single-ledger C-17 serialization, and live permission publication must be integrated before production delivery. This is a controlled, non-streaming internal adapter.

## 6. Canonical source identity and internal application adapter

backend/services/fresh_query_service.py:26 GitHubFixtureBinding derives canonical logical resource identity using the already-published SourceIdentity. For this explicitly controlled mapping, SourceReference.source_id and resource_id are the canonical resource key, and its version is the exact supplied projection digest. The fixture declares the expected source-reference and certificate source/scope pairing, and R8 requires exact agreement with the actual certificate's version bindings. ApplicationFixture rejects a foreign tenant, mismatched source-instance certificate, missing/conflicting canonical binding or substituted projection revision. Explicit repository and commit EntityId mapping preserves the connector source instance and native repository qualifier. A same-SHA commit in another repository, source instance or tenant stays different. Issue/account/PR/document identity equivalence requires a separately approved mapping, especially repository-local identity versus provider-global identifiers.

This is a controlled fixture translation of existing identities, not a certification that a projection contains all historical versions or that a provider-native source revision equals a graph hash. The catalog and ledger data must independently originate from trusted controlled setup. Fixture provenance and exact version become part of the authority check. No Neo4j or Chroma read can supply a candidate to this fresh path, and existing semantic chat/search routes have no fallback into it.

FreshQueryService:71 is internal and explicitly imported with tide-research on the Python module path. It uses the existing get_current_user JWT verification, persisted active user and organization, connectors:read permission and explicit development/demo gate. The caller provides a trusted ApplicationFixture and isolated ReleaseStore. Request data never chooses tenant, principal, grants, source scopes or ledger location. prepare uses run_fresh, claim uses claim_fresh, acknowledgement checks the same authenticated recipient. There is no FastAPI route, HTTP grant writer or production evidence endpoint. Existing graph, vector and chat authorization gates are unchanged.

Controlled application acceptance used actual FastAPI test-client login, actual SQLite application identity rows (in-memory backend fixture), real temporary Chroma and a fresh SQLite TIDE ledger, with a synthetic canonical GitHub commit. The test wrote a foreign-tenant record through canonical graph normalization and foreign vector documents into real Chroma, attempted mismatched tenant/revision/source-instance mappings, and demonstrated they cannot enter the controlled temporal catalog. The actual exact ownership claim returned the one authorized synthetic owner and its source/version; an independently authenticated wrong principal could not claim. A revoked certificate withheld a pending release and future query. Production and disabled demo settings both refused the service, and OpenAPI contained no fresh route. No actual Neo4j execution was needed for this adapter because no graph query is registered; the prior milestone's actual graph acceptance remains separate.

To reproduce the controlled application test, use a disposable backend export without .env, set POSTGRES_URL to fresh SQLite, JWT_SECRET to generated test input, PYTHONPATH to installed dependencies plus tide-research, and run backend/tests/test_durable_fresh_service.py with pytest. The test itself constructs the temporary temporal ledger, exact fixture mappings and certified policy. It requires no external provider, model, credential, or live enterprise data.

## 7. Failure and concurrency acceptance

| Case | Verified coverage |
|---|---|
| All four templates and historical points | test_all_templates_historical_native_exact_and_claim; each R8 delivery compared byte-for-byte to B0's sealed projection; Antony's test_sealed_replay independently compares 4 templates × 12 authority states with the oracle |
| Exact empty versus missing history | test_withholding_and_exact_empty; zero rows with certified complete deny, insufficient with incomplete temporal coverage, no receipt for unavailable authority |
| Historical corrections, observed basis, VT range/frontier | Arnold test_certification_vt, test_closure_a2, existing ledger and evaluator suites, all five strict AT01 lanes |
| Missing/stale/ambiguous authority, source version or mapping | test_withholding_and_exact_empty, test_guarded_release overlap/independence and replay; explicit wrong certificate source-scope binding withheld |
| Unauthorized alternative witnesses | test_denied_alternative_witness_is_absent_from_claim compares actual authorized sealed projection, and upstream replay compares full native witness alternatives |
| Before evaluation, just after evaluation and before seal | Actual certificate withdrawal in test_withholding_and_exact_empty, test_revocation_after_b0_prevents_sealing and test_revocation_during_evaluation_and_dispatch. Injected event calls publish on real ledger, not a fake authorization result |
| Stale snapshot, late coverage loss | Future epoch refusal and test_data_coverage_change_after_snapshot_prevents_sealing change the real SQLite coverage after evaluating, prior to seal |
| Revocation before claim | Actual durable policy replacement between seal and claim, withheld by C-17 |
| Expiry and foreign tenant/principal | test_concurrent_claim_foreign_recipient_expiry_and_restart; actual clock advance, both foreign tenant and same-tenant wrong principal refused |
| Concurrent claim and worker recovery | Two independent connections/threads race claims, exactly one wins; restart/reopen cannot claim again. Recovery voids abandoned claim with no transport callback. Upstream release_claim_probe and guarded multiprocess tests exercise independent worker processes |
| Restore and lineage rotation | test_old_receipt_withheld_after_policy_rotation_and_backup_restore and upstream test_release / test_guarded_release. Backup copy restored to separate path, both lineages invalidate old receipts |
| Canonical and graph/vector mismatch | Actual backend test described in §6; graph normalization and real Chroma ingestion in isolated data; only explicit trusted mappings accepted |

No new conflict semantics were invented. The frozen B0 evaluator has exact, insufficient_data and unavailable statuses; an applicable runtime conflict has a distinct internal category but no production or new B0 conflict representation. P-14/P-17 remain pending.

## 8. Regression and integrity evidence

Commands used the local Python 3.12 runtime and installed isolated site-packages with PYTEST_DISABLE_PLUGIN_AUTOLOAD=1, pytest -p no:cacheprovider and unique disposable basetemp. Research full run enabled TIDE_AT01_STRICT=1, TIDE_AT01_STORE=at01_store_adapter:real_store, TIDE_AT01_POLICY=at01_policy_adapter:acquire and TIDE_AT01_ORACLE pointing to the unchanged independent oracle_main.py. The frontend regression ran separately after concurrent resource contention.

| Run | Result |
|---|---|
| Selected Arnold/Antony preflight before adapter refactor (test_certification_vt, closure_a2, release, guarded_release, graph, projection) | 131 passed in 39.15 s |
| Strict full tide-research/tests and integration-tests | 422 passed, 4 optional actual Neo4j projection tests skipped, 219.58 s |
| Five strict fresh AT01 lanes within the full research run | Synthetic store/synthetic policy, real store/synthetic policy, synthetic store/real policy, real store/real policy and independent oracle each 94/94 |
| Final strict AT01, policy replay, closure, integrity and R8 controls rerun after all refinements | 38 passed in 33.46 s; all five strict fresh lanes 94/94 again, overlaps full run |
| Final focused teammate + R8/integrity regression prior to last source-scope refinement | 215 passed in 43.38 s, overlaps full research run |
| Adapter final cases | 19 passed in 3.48 s in final focused suite; six cases added beyond the 13 included in the full research run |
| Backend full isolated export | 197 passed, 2 disposable Neo4j opt-in tests skipped, 1 existing Starlette/httpx warning, 100.13 s |
| Final internal application test after source-scope/production-gate refinement | 1 passed in 2.05 s, existing warning; overlaps backend full run |
| Frontend standard regression, isolated rerun | 58 passed, 2 opt-in live HTTP checks skipped, 14.36 s |
| Frontend production build | Passed, 5.79 s |

The R8 integrated replay in the broad research run reported 28/28 matched outcomes and 12/12 matched revocation outcomes. Its integration-tests suite and team integrity controls are also included in the overlapping 215-test focused run. The original frontend attempt while backend/research suites ran timed out waiting for a connector row; the serialized rerun passed without modifying frontend or relaxing assertions. Prior canonical Neo4j and live frontend evidence remains in its preceding published report. The current fresh adapter has no Neo4j or Ollama provider and does not acquire or test live credentials. The opt-in Neo4j tests were intentionally not configured, preserving existing databases. Historical protected artifacts, independent oracle, frozen fixture files, exact B0 source, R8 entry and C-09 dependency vocabulary have no diff against the published canonical baseline. The full strict run includes the frozen research integrity hash checks and original three/four-guard differential tests. No guarded AT01 acceptance is asserted.

## 9. Remaining blockers and recommendations

| Blocker | Responsible owners and required action |
|---|---|
| Canonical C-14 and immutable complete evidence | All four owners: review r2 K-1, A-1–A-4, A-10, N-1/N-2 and R-5/S-1 with exact encoding vectors, certified partitions and source dependencies. A1-M0 r2 independent review remains pending. |
| P-14 and P-17 / conflict | All four owners: approve positive versus exclusive membership and typed conflict/insufficient precedence; independent adjudication, retain all four provisional C-09 guards. |
| Live source/temporal completeness and native identity | Arnold, source owners and Abhishikth: real provider history, deletions/moves, exact source and mapping authority, version/event certification, bounded windows. Current graph projection is not a substitute. |
| Enterprise authorization | Antony and source owners: certified live ACL and inherited permissions, trusted publisher/account mappings, authoritative scopes and revocation. Synchronize application identity/role mutations with the durable authority and resolve disjoint/overlapping outages. |
| Recipient and production release | Arnold/Antony/Abhishikth: receiver-bound durable handoff/acknowledgement, abandoned claim leases, fault injection at real transport boundaries, multi-host ledger, backups and retention, model-input/output release and no streaming until certified. |
| Runtime limits and payload | Abhishikth: hard resource budgets and cancellation, public schema/proof approval, real provider workload and model tests. No research superiority or A4 results claimed. |
| Deployment and migration | All owners: review actual deployment migrations and back up live databases, rehearse with non-production copies, verify controlled-to-live authority split. No live migration in this milestone. |

## 10. Proposed commit inventory and decisions

All imported and added paths below are proposed for a later reviewed commit. Existing untracked phase2-architecture-readiness-audit-2026-12-20.md is excluded. No commit, push, merge, rebase or main/integration modification is authorized for this turn.

The final inventory was matched against the complete tracked/untracked diff. Twenty-two files are byte-identical to the selected contributor blobs, one (guarded.py) has the private fresh-path refactor, four are new adapter/test files, and this report is the remaining file. Scanning the proposed files found no provider-token patterns, private-key blocks, machine-specific absolute paths, generated databases or unexpected binaries. This is a targeted publication review, not a general-purpose secret-scanning certification.

Exact proposed paths (28):
~~~text
backend/services/fresh_query_service.py
backend/tests/test_durable_fresh_service.py
tide-research/docs/durable-fresh-query-integration.md
tide-research/intelligence/durable_fresh.py
tide-research/migrations/ledger/0005_releases_and_projection_lineage.sql
tide-research/migrations/ledger/0006_release_binding.sql
tide-research/migrations/ledger/0006_vt_certificates_and_event_completeness.sql
tide-research/migrations/ledger/0007_release_authority_and_claims.sql
tide-research/tests/release_claim_probe.py
tide-research/tests/test_certification_vt.py
tide-research/tests/test_closure_a2.py
tide-research/tests/test_durable_fresh.py
tide-research/tests/test_graph.py
tide-research/tests/test_guarded_release.py
tide-research/tests/test_projection.py
tide-research/tests/test_projection_neo4j_live.py
tide-research/tests/test_release.py
tide-research/tide/certified_acl.py
tide-research/tide/connectors/core.py
tide-research/tide/connectors/jira.py
tide-research/tide/document_access.py
tide-research/tide/graph.py
tide-research/tide/guarded.py
tide-research/tide/maintenance.py
tide-research/tide/ops.py
tide-research/tide/projection.py
tide-research/tide/release.py
tide-research/tide/store.py
~~~

| Milestone | Decision |
|---|---|
| Controlled, internal fresh-query adapter review on this feature branch | **GO** subject to review and explicit later publication approval |
| Joint shared-contract closure, approved provider mapping, independent exact replay, deployment design | **GO** for review and isolated research after approval |
| Production fresh-query endpoints, live enterprise ACL, model or agent evidence delivery | **NO-GO** until the production gates above close |
| Production A1 / guarded reuse / guarded AT01 | **NO-GO** until joint A1-M0 and downstream approval and acceptance |
| A4 | **NO-GO** |

Work remains unstaged on the requested isolated local feature branch at 5db9798f76c13863cc8790417384bfebe8da1b0e. Existing databases and credentials preserved. No production route was added.

## 11. Final publication acceptance — 20 December 2026

The subsequent user approval authorizes committing and publishing this controlled-development feature branch after final review. The pinned parent is still 5db9798f76c13863cc8790417384bfebe8da1b0e. Independent remote inspection confirmed the six upstream refs and their exact SHAs in §1 remain at the reviewed values. The destination feature branch is new. Main remains at 8bf84f9d887808e2a3824e33fcc71ffb70ecd69b and phase-2-integration remains at 6fbac888da671e3535b29e716212ff568d08255a before publication.

The complete 28-path inventory matched the actual working-tree changes, with the known separately maintained audit excluded. Exactly 22 imported files match the pinned Arnold and Antony source blobs byte-for-byte. The remaining six are the documented guarded.py private refactor, four new adapter/test files, and this report. The refactor retains the original public fresh signature, semantic preflight, B0 evaluation and C-17 protocol. Review of the private preparation/evaluation/seal split confirmed the additional identity consistency check and read-only fact map. One ReleaseStore implementation and the original authorized_claim are used throughout. No dependency manifest, existing API route, frontend, frozen B0 evaluator, visibility, policy, template, independent Oracle, fixture, benchmark or C-09 dependency source changed.

The controlled application gateway requires verified JWT identity, persisted active organization membership, connectors:read, development mode and explicit demo mode. It receives a trusted fixture catalog and dedicated isolated ledger through internal configuration. The durable read requires exact snapshot/fence, current complete certified ACL pin, declared query scopes, unique resource/version bindings and the controlled source-to-certificate mapping. Denied facts are removed by B0 before logical evaluation. Exact answers pass the existing R8 typed proof/scope checks and nonexact outcomes have no releasable bytes. No semantic or model fallback is registered. The only application references to FreshQueryService are the new internal module and its tests, and OpenAPI contains no fresh endpoint. Delivery repr excludes the raw internal Claim, and the new adapters do not log proof, response payload, credentials or claim token. Internal ReleaseStore objects and SQLite files remain trusted process data and require the existing isolation boundary.

Release linearization occurs when the recipient-bound exclusive claim commits in the shared SQLite ledger transaction. The exact sealed response bytes are hashed and authority, expiry, lineages, current fence and the certified policy are rechecked at claim. Concurrent workers on one host sharing the same database have one winning claim. Completion or void clears pending payload/proof; ambiguous abandoned dispatches are voided by default without redelivery. This does not establish a multi-host guarantee, exactly-once external delivery or secure erasure. Application identity admission uses a separate SQL session and intentionally ends previous read transactions before checking current rows. Use a dedicated application read session. A committed local account deactivation withholds a claim even without a corresponding ledger policy update, as demonstrated by the isolated additional admission probe. The sealed receipt remains in the ledger until its own authority/expiry changes; the application-role check and C-17 claim are not atomically serialized across databases. Production integration requires durable synchronization of local and provider revocations, trusted live ACL publishers, recipient acknowledgement and separately approved resource/proof limits. No live enterprise ACL certification or production delivery is claimed.

Fresh-only acceptance was rerun on the reviewed tree:

| Publication review run | Result |
|---|---|
| Combined temporal certification, closure, shared release, guarded-release, graph/projection, new fresh adapter, independent integrity/AT01, v2 policy and R8 integration tests | 235 passed in 80.68 s |
| Strict fresh AT01 within that combined run | All five lanes 94/94 |
| Isolated authenticated internal backend adapter | 1 passed in 2.83 s, existing Starlette/httpx warning |
| Additional isolated application-admission probe, derived from the existing backend test in a disposable export | 1 passed in 2.95 s, existing warning. No addition to the proposed commit. |

The original full backend/research/frontend and build logs in §8 were independently checked against their reported results. The focused publication runs overlap those counts. P-14, P-17 and all 30 r2 unresolved top-level decisions remain open. All four provisional C-09 guards and the exact four B0 templates are preserved. Fresh AT01 is not guarded AT01 acceptance. The candidate-file scan found no unexpected binaries, generated databases, temporary artifacts, provider-token patterns, private-key blocks, machine-specific absolute paths or long literal secrets. The synthetic login inputs are existing controlled test fixtures.

**Final review decision: GO for publication of the 28-file controlled-integration commit only.** Production evidence delivery, production A1, guarded reuse, guarded AT01 and A4 remain NO-GO. No material correctness or security defect was found within the reviewed controlled scope. The user-authorized commit message for this publication is:

~~~text
feat: integrate durable fresh TIDE execution with application intelligence
~~~
