# Canonical source identity and authorized GitHub graph integration

## Status and baseline

Implementation review candidate. Starting branch phase-2-integration at 6fbac888da671e3535b29e716212ff568d08255a, also the fetched remote integration head. Work is on feature/abhishikth-canonical-source-identity, created from that commit. Contributor branches were inspected through the earlier audit and remain separate. The untracked phase2-architecture-readiness-audit-2026-12-20.md was preserved. A1-M0 r2 and its 30 unresolved rows are outside this application identity decision.

## Root cause and architectural decision

The original GitHub script used normalize_github_data with github:repository:owner/repo and github:commit:SHA. The old direct graph writer used owner/repo and unqualified SHA. The graph endpoint derived repository names from connector configuration URLs and accepted r.id or r.url matches. A prefixed row without URL could not match either selector. Chroma separately used tenant and connector-qualified names, while ordinary GitHub sync only updated Chroma. A global repository graph could mix tenants, forks or repeated author names. The backend-wide GitHub credential also used the configured global target independently of the connector's URL.

The new normal entry point is the authenticated GitHub connector sync. It validates the connector binding, retains provider-native identities, stages graph and vector projections from the same transformed data, checks their completeness and publishes a shared revision. Application readers resolve explicit controlled-demo grants using the current SQL publication. Both graph endpoints and each relationship must be authorized in that publication's resource universe.

### Identity contract (application github-source-v1)

| Concept | Representation |
|---|---|
| Provider identity | github.com and positive integer native repository/account IDs |
| Tenant | Trusted organization ID from the connector and current user |
| Source instance | Existing stable connector ID, isolated per binding until source-instance equivalence is certified |
| Connector binding | SQL connector record and validated configured HTTPS repository URL |
| Repository alias | Case-insensitive owner/repo for binding and disambiguation. Preserved provider spelling for display. Mutable alias and URL are separate from the native resource key. |
| Repository identity | github-source-v1:tenant:github.com:instance:repository:native_id with opaque components percent-encoded |
| Commit/account identities | Repository resource key plus kind and native SHA or account ID. Account keys are deliberately repository-scoped for this graph projection. |
| Issue/PR identities | Repository, kind and id-N when present. number-N is a separate repository-qualified fallback namespace. No inferred equivalence between those namespaces. |
| Missing repository/account identity | Missing repository ID refuses canonical publication. Missing account ID preserves the commit without claiming an author relationship. |
| Document identity | Repository plus readme:root or document:path. Revision-scoped content and chunks remain distinct. Live document derivatives need immutable original revision and locator contracts later. |
| Relationship identity | Source key, directed kind and target key hashed under the explicit edge namespace |
| Physical projection | SHA-256 over canonical sorted compact UTF-8 JSON binding, transformed data and schema/connector name. Graph physical IDs include projection and logical key. Vector physical IDs share that resource key and projection, plus chunk suffix. |
| Publication | Unique publication token, currently eligible physical projection, verified native binding and complete resource universe in SQL |
| Authorization observation | Separate unique generation per explicit grant, publication, principal, tenant, effective resource allow-set and expiry in UTC microseconds |

The same native repository can be observed through two different connectors without sharing authorization or storage identity. A rename changes projection content and display alias while preserving the repository, commit and account resource keys under the original binding. A rebind to a different native repository produces different keys. Global names are only inventory hints.

Source identity is separate from C-14 canonical query identity, immutable A1 bundle identity and TIDE's temporal/policy contexts. Future mapping can translate provider, certified source instance, kind and native components to the existing EntityId and FactReference model. The application projection hash is a content version, with no TT epoch or release lineage claim. A1 will consume explicit source versions, provenance and resource grants. A2 will require complete source change events, absent-match guards, and coverage/source-version dependencies. A3 will need the approved durable authority and serialized recipient-bound release. R8 must use that common authority for model-input and output handoff. Multimodal derivatives require parent version, native source ID, extraction revision, representation digest and typed region/interval locator. No TIDE contract was finalized or changed here.

## Implementation and file inventory

| Area | Files |
|---|---|
| Identity and migration | backend/knowledge/source_identity.py, source_migration.py, normalizers.py; backend/scripts/plan_source_migration.py, github_to_neo4j.py |
| Ingestion and storage | backend/connectors/github/connector.py, backend/services/github_service.py, indexing_service.py, connector_orchestration_service.py, connector_service.py, demo_seed.py; backend/graph/github_ingestion.py, neo4j_service.py |
| Controlled authorization | backend/models/source_projection.py, backend/services/source_access.py, backend/auth/dependencies.py, backend/config/settings.py |
| Retrieval and schema | backend/api/graph.py, search.py, chat.py; backend/services/graph_context_service.py; backend/knowledge/retrieval.py; backend/schemas/graph.py |
| UI | frontend/src/services/api.ts, components/EntityIcon.tsx, components/graph/EntityDetails.tsx, GraphNode.tsx, GraphToolbar.tsx |
| Tests | backend/tests/source_fixtures.py, test_source_identity.py, test_graph_api.py, test_graph_context.py, test_chat.py, test_demo_integration.py, test_knowledge_search.py, test_multi_connector_routes.py; frontend/src/graph.test.tsx |

GitHubConnector.transform_data retains IDs. SourceIdentity owns resource key encoding. normalize_github_data builds graph entities and relationships with projection-qualified storage IDs. github_documents shares the same logical resource keys. Neo4jService.write_github_projection uses new CanonicalSourceEntity and CANONICAL_RELATION namespaces, additive uniqueness constraints and one graph writer transaction. The writer checks expected entity and edge counts. Chroma indexing uses versioned IDs and validates the expected document count for the projection. Previous and legacy data are left in storage. Repeated staging of the same transformed data uses the same graph and vector IDs.

The application DB schema adds github_source_projections and github_source_projection_grants tables through the existing Base.metadata.create_all initialization. A fresh publication token withdraws prior availability before provider I/O. A compare-and-set on that token activates the new projection only after successful graph and vector writes. A failure leaves staged content inaccessible. This provides a publication barrier across the two projections, with no distributed transaction or physical deletion claim. Duplicate delivery and competing sync completions cannot publish over a different token. Recovery reconstructs from a complete newly verified source observation. Actual connector pagination/history completeness remains a provider concern outside this demo.

## Authorization and application behavior

* Production knowledge routes require both development environment and explicit demo mode. There is no HTTP grant administration endpoint and no automatic grant based on a connector configuration, URL, role, service account or successful sync. The controlled trusted publisher publish_demo_grant takes a complete explicit effective allow-set for one principal and one publication. Absence denies access. Incomplete observation withdraws the grant. Expiration, publication replacement, connector deletion/configuration changes, failed connector fetches and authority withdrawal prevent reads.
* Configured per-connector credentials retain their normal role. A global backend token requires an explicitly configured GITHUB_CONNECTOR_ID matching the actual connector, demo development mode and an exact configured repository alias. Existing installations that previously relied on the implicit global token must explicitly bind it to the intended demo connector or configure connector credentials. No existing credential was changed. A native repository mismatch with the previous verified binding is refused before indexing. A rename observed under the same native ID preserves logical keys. A provider HTTP redirect or configuration/alias change may require reconfiguring the connector and a new authorization observation.
* Graph read queries use only current ReadScope objects derived from trusted SQL state, joining tenant, connector, source instance, repository, projection and explicit authorized resource IDs. All of source node, edge and target node must match the exact scope. The API and chat revalidate authorization before delivery. Model input is checked before generation, and a changed grant withholds the buffered response. An effective-grant replacement has a distinct generation even when the set recurs. These checks are controlled demo safeguards. The approval and synchronized durable C-17 model-input/response release protocol remains a future milestone.
* Chroma filters include the same tenant, source instance, connector, repository, publication's physical projection and resource allow-set. Filter application precedes ranking/count. No legacy GitHub row with a mismatched schema/projection or no grant is admitted. Search status counts only the selected current projection resources for GitHub. Existing Jira, Confluence and Slack demo vector retrieval retains the established tenant and connector boundary. Their graph neighborhood expansion is withheld because no resource-level endpoint authority exists. Certified provider ACL coverage for those sources remains pending.
* The former unscoped graph/semantic retrieval helper is replaced with a scoped facade. The obsolete GitHub CLI cannot write an unscoped graph and directs operators to authenticated connector sync. The API schema still returns nodes and directed edges, with GitHub issue and pull-request node types added. The frontend displays the provider SHA from the label for canonical IDs while remaining compatible with legacy Commit: identifiers. Query aliases never drive raw graph matches.

Controlled grants are an application integration port for synthetic or independently authorized demo resources, not live provider ACL certification. The model deliberately leaves Antony's production ACL, synchronization, durable lineages and release ordering untouched. Trusted storage and publisher assumptions are necessary. No production endpoint or authorization override has been enabled.

## Staged migration and rollback

1. Back up SQL, Neo4j and Chroma using their normal administrative procedures before a future deployment. Existing databases were not opened for migration in this task.
2. The metadata-only graph_inventory and vector_inventory functions accept explicitly supplied operator storage clients. Graph inventory uses a read session and paged metadata query. Vector inventory pages GitHub metadata. Export the records as InventoryRecord values and separately supply verified SourceIdentity bindings obtained through authoritative provider/tenant records. Do not use configuration names as proof of identity. Inventory and reconstruction planning do not expose graph content to the application.
3. Run the offline dry-run planner from backend:

~~~powershell
python -m scripts.plan_source_migration path/to/metadata-inventory.json
~~~

Input is a JSON object with inventory rows and verified_bindings rows using the dataclass fields. The planner reports reconstruct, ambiguous, unverified, conflicting_native_identity and canonical_inventory statuses. A bare or prefixed legacy repository name or URL never assigns a tenant. Even reconstruct candidates require a scoped verified binding. Do not copy old unscoped text or relationships.

4. Reconstruct through authenticated connector sync into the canonical projection namespace, ensuring native repository identity, vector counts and graph entity/edge counts match. Same normalized payload uses identical resource and physical IDs. Failed graph/vector or superseded SQL publication leaves the staged projection unselected. An operator supplies a complete controlled grant only for an independently authorized dataset and the successful publication. New readers query only that publication. Old rows remain intact; they require source-backed reconstruction to become available.
5. For rollback, the trusted withdraw_publication function compares the observed publication token, disables visibility and rotates the token. This keeps old and new graph/vector material intact, refuses stale rollback commands and invalidates grants. Reconstruct the verified previous source snapshot through the same staged procedure and publish current, explicit authorization again. Never reactivate old unscoped reader logic or an old permission receipt.

Dry-run invocation on isolated synthetic inventory demonstrated a scoped prefixed repository classified reconstruct, a mismatched native ID conflicting_native_identity, and a bare name with unknown tenant unverified. Regression tests also exercise ambiguous mappings and deterministic ordering across duplicate legacy IDs.

## Verification plan and observed evidence

Backend tested against disposable Python exports of current backend code, a fresh SQLite application database, real per-test Chroma databases, synthetic provider responses and deterministic embedding doubles. No .env files exported, no live credential used, Neo4j endpoint disabled for ordinary tests. Neo4j writer and reader tests use recording transaction/driver doubles, assert exact authorization predicates and parameters and verify response shape. The real graph test requires an explicitly provisioned disposable Neo4j endpoint through AEKOS_DISPOSABLE_NEO4J_URI/USER/PASSWORD. No such service was available in the audit environment. No live Neo4j data was queried.

Frontend uses an actual React render with mocked HTTP graph schema. Canonical repository, contributor, commit, issue and pull-request IDs are passed through the normal API mapping and graph UI. It displays commit SHA, graph relationships, selection and filters. The existing live frontend service tests remain unconfigured. The backend TestClient exercises the real route, RBAC, authorization resolution and JSON schema with controlled graph-driver records.

Strict AT01 and integrity command from root:

~~~powershell
$py = (Resolve-Path '.runtime/python/*/python.exe').Path
$env:PYTHONPATH = (Resolve-Path '.venv/Lib/site-packages').Path
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
$env:TIDE_AT01_STRICT = '1'
$env:TIDE_AT01_STORE = 'at01_store_adapter:real_store'
$env:TIDE_AT01_POLICY = 'at01_policy_adapter:acquire'
$env:TIDE_AT01_ORACLE = (Resolve-Path 'tide-oracle/oracle_main.py').Path
& $py -m pytest -q -s -rs -p no:cacheprovider --tb=short tide-research/tests/test_at01_integration.py tide-research/tests/test_team_integrity.py tide-research/tests/test_closure_controls.py tide-research/tests/test_policy_replay_v2.py tide-research/integration-tests/test_team.py
~~~

Observed 38 passed, all five fresh lanes 94/94, including independent comparison. Existing research, oracle, frozen fixtures, BGE/Chroma measured source bytes and benchmark manifests remain unchanged. There were no production A1, A4 or guarded-cache changes.

Backend command from isolated backend export uses the same interpreter, site-packages, PYTEST_DISABLE_PLUGIN_AUTOLOAD=1, random test JWT_SECRET, POSTGRES_URL pointing at disposable SQLite, NEO4J_URI=bolt://127.0.0.1:1 and unique --basetemp. Execute python -m pytest -q -rs --tb=short -p no:cacheprovider --basetemp <disposable-path> tests. Frontend commands from frontend are npm.cmd test and npm.cmd run build.

### Final observed outcomes

| Suite | Result |
|---|---|
| Backend full final export | 187 passed, 1 skipped, 1 warning in 77.33 s |
| Frontend full serialized rerun | 58 passed, 2 skipped in 14.19 s |
| Frontend production build | Passed in 7.38 s |
| Strict fresh AT01 and integrity/closure/R8 controls | 38 passed in 47.18 s, all five lanes 94/94 |
| Dry-run migration CLI | Passed on synthetic inventory, including ambiguous/unverified/conflicting classifications in tests |

The backend skip is the opt-in actual disposable Neo4j test. The warning is the existing Starlette/httpx deprecation. The two frontend skips require live authenticated application/search configuration. The first backend run during implementation returned 139 passed and 36 failed, largely because old fixtures expected bare graph keys, connector-only access, old vector IDs and old global-token behavior. A following run stopped at three collection errors from the new fixture import. After updating fixtures for explicit authority and fixing the import, 181 tests passed, one skipped and one migration sort test failed for records with identical legacy IDs. Sorting now includes the full inventory record. Intermediate full runs passed 186 tests with one skip; the final suite includes the rollback and resource-subset controls. An earlier concurrent frontend run timed out in one existing connector UI test; the same frontend suite passed when run separately. No assertion was relaxed to resolve that timeout. The successful build includes the final frontend SHA label compatibility adjustment.

The regression exercises both actual in-memory SQLite SQL state and persisted temporary Chroma storage. Graph-driver tests validate Cypher predicates, scoped parameters, staged transaction counts and canonical JSON responses, and the optional real server test remains unexecuted. No live backend process or service claims are inferred from TestClient execution. Final git diff checks confirm no change to tide-oracle, frozen AT01 fixtures, tide-research/tide, benchmarks or measured BGE/Chroma source blobs.

## Remaining limitations and next milestone

The canonical GitHub application boundary is ready for controlled review. Actual live Neo4j Cypher execution, projection constraints against an actual isolated server, and live frontend-to-backend server operation were unavailable. No claim of live private GitHub ingestion, provider-wide history coverage, full source ACL certification or formal M1 completion. Record/source authority across providers, partial ACL scope and complete production provenance remain shared dependencies. Existing non-GitHub vector behavior is still demo-only. Model output recheck is local application withholding rather than the durable dispatch linearization point.

Next milestone after review is **durable fresh-query integration** using the latest Arnold VT snapshot/fence and Antony certified ACL and recipient-bound C-17 interfaces. Test additive database migration in a backup copy, approved explicit source mapping and query identity, real all-template fresh results, complete witness binding, permission withdrawal before model and final receipt claim, and evidence delivery with generic withholding. Production A1-M0 r2 must be reviewed on its own terms. Guarded reuse, formal guarded AT01 and A4 remain gated.

---

# Hardening and live acceptance — 20 December 2026

## Scope and repository status

The local branch is feature/abhishikth-canonical-source-identity at 6fbac888da671e3535b29e716212ff568d08255a. A successful fetch verified that origin/phase-2-integration remains at that SHA. The complete working tree was reviewed against the baseline, including previously untracked identity, SQL, migration, test and documentation files. All changes remain unstaged. No merge, commit, push, Oracle modification, fixture regeneration or production A1/A4/guarded-cache implementation was performed.

| Published reference | Verified HEAD | Integration status |
|---|---|---|
| origin/phase-2-integration | 6fbac888da671e3535b29e716212ff568d08255a | Baseline |
| origin/phase-2-arnold | fb2bc0a7f7b93ca5462d1b47ac880721893b6836 | Current C-17 ledger review |
| origin/antony-phase-2 | cc75c5ceefce29170761b698ed3e03836128a3e5 | Current certified ACL and recipient-bound fresh A3 review |
| origin/feature/alen-production-a1 | 32b7b686864a2c889c3bd6d6a91c9eaa1511cb09 | Revision r2 package published, formal decision review pending |

## Verified defects and corrections

| Finding | Correction and evidence |
|---|---|
| Competing synchronization could overwrite the publication generation using a stale ORM read | source_access.begin_publication now compares the predecessor publication in SQL, refreshes the connector binding after acquiring a write, and fences stale completions. The observed native repository is preserved. test_persisted_publication_concurrency_and_restart uses two concurrent independent sessions against a file-backed SQLite database, closes the sessions and disposes/reopens the engine before recovery. |
| Credential rotation and alias edits erased the established native ID | connector_service.update_connector now invalidates eligibility and rotates the generation while retaining the native repository. Deletion still removes the binding. test_credential_rotation_preserves_native_binding checks stale binding rejection and preserved native ID. A different native repository requires a new connector binding. finish_publication also checks native ID continuity in its SQL predicate. |
| Revocation deleted the grant, allowing a delayed publisher to recreate the revoked observation | source_access.publish_demo_grant now retains an expired empty-grant tombstone and requires the expected grant generation for updates to the same publication. The grant update is conditional on its predecessor and checks the current publication and tenant before commit. test_stale_grant_cannot_restore_revoked_scope rejects an old observation after revocation. Fresh explicitly authorized observations can replace it. |
| Legacy filters could associate a connector ID from one provider with another provider's document type | api/search.knowledge_scope groups connector IDs by exact source type. test_legacy_scope_rejects_mismatched_connector_type_and_rechecks_role injects mismatched Chroma metadata and removes the reader's permission inside a search. search and chat capture and recheck the selected scope before returning results, including legacy-only requests. |
| A caller could pair normalized data with the wrong repository identity | source_identity.projection_id and normalizers.normalize_github_data validate that the payload's native identity and alias match the verified binding. test_mismatched_native_identity_rejected exercises rejection. |
| GitHub docs retrieval forwarded authorization to a URL taken directly from returned item metadata | connectors/github/client.py derives file URLs from the configured GitHub origin, owner, repo and validated immediate docs path. test_docs_fetch_uses_configured_github_origin supplies a foreign URL and verifies that the actual request stays on the configured provider. |
| Large transformed inputs could consume unbounded staging work | Projection rejects over 1,000 records in each branch, issue, commit or docs list, or over 16 MiB serialized normalized payload. Docs retrieval accepts at most 100 markdown files. Embedding batches remain at 32, graph reads at six relationships, with a five-second query timeout. These are controlled-demo limits. Provider response bytes before JSON decoding, cumulative concurrent jobs, retention/garbage collection and scope cardinality remain production resource-budget work. |
| Sync success metadata could be recorded by a superseded synchronization | github_service.sync_github_connector captures tenant, connector ID, name and binding before provider I/O, and records provider success only after conditional ownership and fresh binding validation. Graph staging precedes vector staging, followed by SQL activation. Indexing failure retains provider-sync success while keeping the knowledge projection ineligible. Logging records connector ID and exception class without raw provider exceptions. |

The revised publication sequence is withdrawal and generation allocation, provider fetch/native verification, conditional provider status update, atomic graph staging, Chroma staging and count validation, then conditional SQL activation. SQL serializes the manifest update on this SQLite implementation. Graph and Chroma readers select one exact immutable projection and effective grant. A crash may leave unreferenced physical rows. They remain inaccessible through the application. There is no distributed atomic commit across the stores.

## Actual Neo4j acceptance

Neo4j Desktop 2 was installed. Its distribution contained Neo4j 2026.11.0 and a bundled Java 25 runtime. The prior Bolt port 7687 had no listener. Program binaries and libraries alone were copied into an ignored disposable workspace directory with independently generated authentication, configuration and new database storage. The new Bolt listener ran on loopback port 51288. The existing Desktop instance and its databases were not opened. The initial configuration attempt failed on the removed usage-report setting, which was removed from the isolated configuration before startup. The new server emitted its normal startup telemetry/fleet-discovery notices. No enterprise source data or existing credentials were used. The isolation approach follows the Windows installation and initial-password configuration described in [Neo4j Windows installation](https://neo4j.com/docs/operations-manual/current/installation/windows/) and [initial password](https://neo4j.com/docs/operations-manual/current/configuration/set-initial-password/).

| Acceptance item | Actual server execution |
|---|---|
| Canonical graph nodes, relationships, parameterized Cypher | test_disposable_neo4j_real_canonical_projection ingests four nodes and three edges and executes scoped Cypher reads. The isolated HTTP application also returns the same counts through /api/graph. |
| Constraints and indexes | Actual SHOW CONSTRAINTS and SHOW INDEXES assert both canonical unique-ID constraints and their backing indexes. |
| Transaction rollback | A missing relationship target causes the writer to raise; a subsequent actual MATCH confirms zero nodes from the failed transaction. |
| Idempotence | Repeated ingestion under the same projection produces exactly the original four nodes/three relationships. |
| Rename and revision | Actual old/new renamed projections preserve the logical keys and display distinct aliases under their corresponding exact revisions. |
| Repository-qualified commit | The same SHA is ingested under a second native repository with a distinct resource key. |
| Relationship authorization and tenant | Scope restricted to repository returns no edges, and removing a granted commit endpoint excludes that commit from all returned graph edges. A second tenant's canonical graph is ingested and excluded. |
| Migration | Actual metadata inventory includes a synthetic legacy prefixed repository classified for reconstruction only under the verified tenant/connector binding. The canonical graph remains selected and legacy row is excluded. Source-backed graph reconstruction is exercised using the same ingestion path. |

The smaller recording-driver tests still check precise query parameters and predicates, including all three graph resources. Actual tests above provide independent execution evidence.

## Cross-store failure injection

| Boundary | Evidence and result |
|---|---|
| Before graph writes | test_disposable_cross_store_failure_and_recovery injects document preparation failure. Actual graph count 0 and Chroma count 0, graph/search empty. |
| After graph writes before vector | Same test injects vector indexing failure. Actual graph count 4 and Chroma count 0, publication inactive and graph/search empty. |
| After vector before SQL activation | Same test injects failure in the final publication stage. Actual graph count 4 and Chroma count 3, no readable scope. |
| During SQL publication | Injection updates ready inside the SQLite transaction then raises before commit. Rollback leaves ready false, with neither reader admitting the staged revision. |
| Competing sync | Sequential stale token and actual two independent concurrent file-backed SQL sessions verify predecessor fencing. Recovery allocates a new publication. |
| Withdrawal | Actual graph and vector both become empty after withdrawing the published token, while retained rows remain stored. Old withdrawal token cannot withdraw a newer revision. |
| Revocation | Grant tombstone rejects stale grant generation. Reader revocation during graph retrieval and legacy vector retrieval withholds results. Live HTTP revocation returned zero graph nodes/edges, zero search results and zero chat sources, with generic withholding. |
| Retry/recovery | Actual graph and Chroma counts remain 4 and 3 after retry; fresh grant is required. File-backed SQLite manifest recovery after reopening the engine refuses old completion and grants only the new token. |

The above covers controlled fault injection and SQLite restart/reopen, including actual Neo4j and Chroma in the same application path. It does not establish power-loss durability, cross-process locking across arbitrary hosts, comprehensive process-crash injection at each I/O instruction or atomic third-party authorization changes. Concurrent ingestion with different tenant-qualified source IDs and revision filtering is tested. Production load, storage retention and physical garbage collection require separately approved limits.

## Identity lifecycle

| Event | Continuity and evidence |
|---|---|
| Same connector and native repository, renamed owner/repo | Stable repository and child keys, different alias and projection revision. Actual Neo4j rename and sync tests. |
| Deleted and recreated repository with same alias | Different native ID produces different keys. Existing connector refuses silent rebinding even after credential rotation. Configure a new connector and reconstruct. |
| Deleted and recreated connector | New connector UUID creates a new source instance and keys. Removal deletes the prior SQL manifest and grants. Physical old rows remain inaccessible. test_connector_and_repository_recreation_require_new_binding checks deletion, recreation, new key derivation, legacy staged-row retention and search exclusion. |
| Credential rotation | Native repository ID retained, prior grant/publication invalidated, newly verified sync and grant required. |
| Two connectors for same repository | Conservative isolation, distinct source instance/resource keys. Real Chroma test distinguishes both. |
| Two organizations | Distinct tenant-qualified rows and resource keys. Cross-tenant grant rejected and actual graph traversal isolates tenants. |
| Missing repository native ID | Refused. Missing author native ID retains commit without attribution. Issue local number has an explicitly distinct fallback namespace. |
| Conflicting aliases | Ambiguous selection returns no repository scope. Migration does not infer tenant or native ownership by alias. |
| Future source-instance remapping | Current connector UUID is provisional. Approved certified mapping, lineage transition and reconstruction are required before equivalence or key migration. |
| Repeated or competing ingestion | Content-identical projections reuse physical keys, grant/publication generation changes independently. SQL fencing and actual graph/vector idempotence exercised. |

## Authorization and C-17 joint integration

Verified remote source references include Arnold tide-research/tide/release.py (Authority, ReleaseStore.seal, claim, dispatch, recover), tide-research/tests/test_release.py and tide-research/docs/phase2-closure-arnold.md. Antony's branch contains tide-research/tide/certified_acl.py (Certificate, EffectiveACL, publish, CertifiedPin.certify/decide/require, acquire), tide-research/tide/guarded.py (fresh, _seal, authorized_claim, assess_candidate), tide-research/tide/release.py and docs/antony-guarded-a3-readiness.md.

| Boundary | Current application | Joint requirement |
|---|---|---|
| Source/resource identity | Tenant, GitHub provider, connector instance, repo native ID, object kind/native ID; edge dependency and projection digest | Map only after certified source instance, resource, immutable source revision and complete witness/coverage proof are agreed. Bind source revision to native TIDE FactReference, typed resource identity and certified version mapping. |
| Authorization authority | Explicit synthetic per-principal effective allow-set, publication generation, expiry, stored role/tenant checks; no HTTP grant publisher | Antony's complete current Certificate plus EffectiveACL inheritance, membership, query domain, source/version/resource and policy lineage. An incomplete, expired, unsupported or ambiguous relevant scope is indeterminate. |
| Data and release fences | SQL publication CAS and fresh scope recheck | Arnold Fence and ledger data/authority lineage, committed epochs, trusted clock and exact native snapshot. Capture once and revalidate together under the shared ledger writer. |
| Seal | Buffer results in memory | Arnold ReleaseStore.seal commits exact response bytes and authority evidence under BEGIN IMMEDIATE, with generation, lineage and ACL certification. Antony adds authorization binding/proof, expiry and recipient binding on A3 requests. The signatures differ and require joint reconciliation. |
| Claim/dispatch | Scope recheck before returning HTTP response or sending a prompt | Antony's authorized_claim requires authenticated recipient, verifies binding and exact bytes/fence/authority under serialized writer, and exposes payload only on claim. Arnold's generic dispatch callback is insufficient for A3-bound receipts. Reconcile receiver acknowledgements and recovery; an HTTP response after a final recheck can race with a later revoke. |
| Model input/output | Demo prompt recheck, final buffered answer withholding | Separate durable release/claim for authorized model input and final response, bound to actual model/recipient, evidence lineage and lease. No unrestricted streaming, tool output or external action on stale authority. |
| Guarded reuse | None | Antony's assess_candidate remains diagnostics-only. Complete A1 compiler, alternative witnesses, C-09 guards, version and absence dependencies and approval of r2 required. |

Public graph, search, search status and chat require connectors:read, current active organization membership and explicit development demo mode. Connector registration/sync retains existing RBAC. No production knowledge read was enabled. Trusted complete grants are test/demo data, and local role/allow-set semantics have no provider ACL certification. The existing storage token field, organization-wide legacy demo connectors, provider-specific ACL synchronization and native mapping remain deployment gates. Current response handoff cannot guarantee revocation ordering after the recheck. Neither team's research implementation has been merged into this branch.

## Application and research acceptance

The isolated FastAPI process uses file-backed SQLite, temporary persisted Chroma, the actual disposable Neo4j server and local Ollama Qwen3:1.7b. GitHub normalized provider data and embeddings are controlled synthetic doubles. Connector registration and synchronization use the actual authenticated API. Native repository/commit/resource properties come from the normal canonical ingestion and SQL publication path. A trusted offline test process installs explicit grants in the isolated SQL database. No repository properties are manually patched. The graph route returned four canonical nodes and three relationships, and the successful vector publication contained three documents. The actual React live integration suite invokes profile, connector, graph, semantic search and chat endpoints over loopback HTTP and renders the canonical graph. Its two previous skips are now exercised. The frontend test sets the viewport to desktop width so the conversation sources panel is present. It also navigates to the graph and checks the authorized canonical IDs and rendered node buttons.

Fresh AT01 was executed with strict variables in the command above. All five lanes passed 94/94 comparisons, and all 38 research integrity, closure and R8 controls passed in 35.17 seconds. The protected Oracle, frozen fixtures, four provisional C-09 guard families, research implementation and historical artifacts have no working-tree changes. No A4 or research superiority claim.

| Regression suite | New evidence |
|---|---|
| Backend full acceptance export | 197 passed, 1 pre-existing Starlette/httpx deprecation warning, 89.45 s, zero skips, including both actual Neo4j tests |
| Additional final lifecycle test | 1 passed, 1 pre-existing warning, 1.44 s. This test was added after the 197-test full run, for 198 distinct passing backend tests across the two runs. |
| Frontend standard regression | 58 passed, 2 opt-in skips, 14.39 s |
| Frontend live authenticated test | Both opt-in tests passed, 5.56 s, with actual graph visualization and Ollama chat |
| Frontend production build | Passed TypeScript checking and Vite build in 4.72 s |
| Strict fresh AT01 and research integrity | 38 passed, all five lanes 94/94 |

The initial hardening backend run had two status regressions (191 passed) after moving the provider status update. Conditional provider success recording fixed both without weakening publication checks. Initial live frontend attempts passed sign-in but failed to locate the collapsed conversation context at the default viewport. Desktop viewport setup fixed this and both actual HTTP tests pass. The first full frontend hardening run also exposed the recurring connector test race: a refresh unmounts the prior group after the connection status appears, so the test could click a detached button. The test now waits for the persisted refreshed status and reacquires the mounted group. The full suite and build passed on rerun without removing assertions. A direct authenticated chat request returned main and feature from the synthetic repository and three GitHub sources using actual Qwen3:1.7b. After revocation, actual HTTP graph/search/chat withheld all data. The isolated application process was stopped and restarted with the same SQLite and Chroma paths, and fresh login still returned zero graph nodes and zero searchable documents. The original EKOS database is intentionally untouched. Both isolated application and Neo4j listener processes were stopped after acceptance. End-to-end evidence uses authorized synthetic data, so live provider access, BGE model inference, enterprise ACLs and production workload performance remain unverified.

## Proposed publication inventory

Exactly the following 41 paths are proposed for this branch commit. The preexisting untracked architecture-readiness audit is retained separately for user review.

~~~text
backend/api/chat.py
backend/api/graph.py
backend/api/search.py
backend/auth/dependencies.py
backend/config/settings.py
backend/connectors/github/client.py
backend/connectors/github/connector.py
backend/graph/github_ingestion.py
backend/graph/neo4j_service.py
backend/knowledge/normalizers.py
backend/knowledge/retrieval.py
backend/knowledge/source_identity.py
backend/knowledge/source_migration.py
backend/models/source_projection.py
backend/schemas/graph.py
backend/scripts/github_to_neo4j.py
backend/scripts/plan_source_migration.py
backend/services/connector_orchestration_service.py
backend/services/connector_service.py
backend/services/demo_seed.py
backend/services/github_service.py
backend/services/graph_context_service.py
backend/services/indexing_service.py
backend/services/source_access.py
backend/tests/source_fixtures.py
backend/tests/test_chat.py
backend/tests/test_demo_integration.py
backend/tests/test_graph_api.py
backend/tests/test_graph_context.py
backend/tests/test_knowledge_search.py
backend/tests/test_multi_connector_routes.py
backend/tests/test_source_identity.py
frontend/src/components/EntityIcon.tsx
frontend/src/components/graph/EntityDetails.tsx
frontend/src/components/graph/GraphNode.tsx
frontend/src/components/graph/GraphToolbar.tsx
frontend/src/connectors.test.tsx
frontend/src/graph.test.tsx
frontend/src/liveBackend.test.tsx
frontend/src/services/api.ts
tide-research/docs/canonical-source-identity-implementation.md
~~~

Proposed commit message

~~~text
feat(knowledge): harden canonical GitHub identity and authorized projection publication
~~~

Candidate path and changed-line review found only Python, TypeScript/TSX and Markdown. No added tracked binary, .env, database, model cache, test logs or generated temporary artifacts. A pattern scan of added lines and new files found no provider-token patterns, private-key blocks, long assigned secrets or machine-specific absolute user/project paths. Known demo credentials and synthetic test values are intentional fixture inputs. The existing 42-path working tree includes the separately preserved audit. No paths were staged. Existing inherited test databases on the baseline are unchanged and excluded from this proposed commit. This targeted scan is not a general secret-scanning certification.

## Recommended next milestone — durable fresh-query integration

| Work item | Owner and acceptance criterion |
|---|---|
| Shared identity and ABI closure | Abhishikth, Alen, Arnold, Antony. Review r2 decision register formally. Approve canonical query and bundle identity, deterministic typed encoding, source instance and native resource/version mapping, evidence completeness, template/mapping/schema revisions and durable lineage semantics. Preserve all four C-09 guards. |
| Common fresh ledger adapter | Arnold and Antony. Reconcile release signatures, source/version bindings and certification lifecycle in an isolated migration; bind exact VT/TT snapshot and fence, test stale data/policy/restore/ABA and lease expiry. |
| Application authority adapter | Antony and Abhishikth. Only certified complete provider authority supplies exact resource bindings, including graph endpoints, source revision, all relevant query domains and negative/empty-result authority. Missing, expired or ambiguous observation withholds. No automatic grant on sync. |
| Fresh native evaluation path | Alen and Abhishikth. After approved contracts, connect four exact fresh templates and private native evidence through canonical typed request, immutable snapshot, independent Oracle comparison and complete witness mapping. No cache reuse. Validate equal order/multiplicity and interval endpoints, permitted empty/negative results and frozen AT01 lanes. |
| Model and response release | Arnold, Antony and Abhishikth. Seal exact bytes and bind recipient, evidence proof, source/version, authority lineage and leases. Use authorized claim for model input, final output, agent tool handoff and acknowledgements. Test denial before prompt, revoke during inference, claim race, wrong recipient, expiry, crash before/after claim, ambiguous acknowledgement and restart with fresh evaluation. Buffer full responses; recover with generic withholding. |
| Resource and isolation acceptance | Abhishikth. Add provider streaming limits, bounded jobs/retention, certified source lineage migration, actual model and embedding tests and controlled serial/concurrent workloads. Measure retrieval accuracy and latency under defined datasets before A4 work. |

The next implementation requires approval and the shared contracts above. Controlled GitHub staging and research fresh-query adapter experiments can proceed after review within their isolated scope. Production fresh-query release, production A1, guarded reuse, formal guarded AT01 and A4 remain gated.


## Final gate

| Milestone | Decision |
|---|---|
| Publish the reviewed canonical-identity feature branch after explicit approval | **GO** for controlled development collaboration. The final inventory was matched against all 41 proposed paths, git diff --check passed, the index remains empty and no secret/binary/database additions were identified. |
| Enable controlled demo graph/search/chat from the canonical projection | **GO** on isolated and explicitly authorized data, including real Neo4j, Chroma and Ollama. |
| Deploy to existing EKOS data or enable production knowledge reads | **NO-GO** until backup-copy migration acceptance, certified provider ACL/source mapping, production resource budgets, and durable recipient-bound model/response release are agreed and verified. |
| Begin joint durable fresh-query integration | **Conditional GO** for the approved contract and isolated fresh research adapter work. Joint contract reconciliation and r2 approval precede production integration. |
| Production A1, guarded reuse, formal guarded AT01, A4 | **NO-GO**. Retain the current gates and four provisional C-09 guards. |

Publication itself awaits the user's explicit review and approval. The branch remains at its pinned commit with the proposed changes unstaged and the independent audit retained. Existing live data, credentials and research files were preserved.
