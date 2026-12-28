# FI-3 · GitHub to V3 · 28 December 2026

**Controlled engineering GO. Genuine dispatch NO-GO.** Worktree D:\PROJECTS\EKOS\final-integration, feature/abhishikth-final-integration. No commit, push, merge, provider execution or account provisioning. The private profile and certified issuer were absent. Previous grants do not authorize this worktree. No private data or credentials copied.

## Revisions and files

Refreshed origin and checked 25 advertised heads. All [FI-2 pins](../fi2/README.md) still matched. No new teammate implementation imported.

|Line|Commit|
|---|---|
|Productization HEAD|b588b68b3618c3c247ad9506e3a5b631cc409411|
|Research reference only|a2535e4e18c0c251f2651a62499ced581d8dfd81|
|Arnold temporal|d23e97a98b4dda9fb4b55f9a4efa1b42e4b07de2|
|Arnold geometry|4a45e1624f8b9f467373298aa8a5179b4220b4b2|
|Arnold extraction|b53dda861addd69ba95ba8a9bae6f2188396bb72|
|Antony authorization|c9b6117af5ead71fd25396830b5bacd7dc4cea60|
|Alen A1 review|32b7b686864a2c889c3bd6d6a91c9eaa1511cb09|
|Alen Oracle|74378ffb45f91ba9e4a52a88b96526e906f4d46f|

All 37 FI-2 paths match [their pre-change SHA-256 inventory](fi2.json). FI-3 adds the following 15 paths to the working diff.

|Files relative to worktree|Disposition|
|---|---|
|backend/api/connectors.py, backend/schemas/connector.py, backend/services/github_readiness.py|Add per-connector advisory publication, current account scope and V3 mode to the existing authenticated list. Sync managers may see publication state. Unscoped readers receive no publication confirmation. Private review skips real grants.|
|frontend/src/components/chat/ConnectedSources.tsx, frontend/src/githubReadiness.test.tsx|Display these statuses on the existing Connectors page, including fixture and blocked states. Existing sync, last sync, error and retry controls retained.|
|backend/services/github_service.py|Require post-index readback of exact IDs, text and metadata in batches of 32 before finishing publication. Preserve withdrawal on failure. Does not verify embedding quality, graph contents or historical coverage.|
|backend/knowledge/normalizers.py, backend/services/github_preflight.py|Reuse the unchanged edge key derivation. Internal diagnostic compares one current full application scope against an independently supplied controlled inventory and the certified ledger read view. Check every endpoint, relationship, stored version, projection query, recipient policy and grant generation. Recheck after reading. No public route or release token.|
|backend/services/knowledge_chat.py, backend/tests/test_knowledge_chat.py|Remove bare callable dispatch. Require the existing explicit FixtureProvider, revalidate the bound snapshot and label sources. Reject missing or unqualified providers with a specific unavailable answer and no fallback. Preserve prior calculations and mid-turn withdrawal tests under the explicit fixture issuer.|
|backend/tests/test_fi3_github.py|Authenticated connector, graph, vector, V3 and separate certified inventory regressions.|
|docs/fi3/README.md, docs/fi3/fi2.json, docs/fi3/measure.py, docs/fi3/controlled.json|Report, preservation manifest, instrumented test replay and [raw controlled samples](controlled.json).|

## Observed workflow

1. Disposable seeded users authenticated through FastAPI TestClient. A mocked GitHub response passed through the real sync endpoint, orchestration, normalizers, graph writer interface, temporary Chroma and publication. The fixture had four entity keys and three relationship keys. Embeddings were deterministic doubles. No live provider, Neo4j server, external browser or previous user account participated.
2. A missing scope returned no search results. After explicit fixture grant, authorized search returned the expected synthetic commit URL ending in /team/demo/commit/abc123. The graph driver double replayed a normalized commit BELONGS_TO repository edge through the real graph reader. The ungranted manager received neither graph nor search evidence. No live URL existence claim.
3. The controlled grant alone could not answer V3. Only the test issued a FixtureProvider from the scoped catalog after comparing document IDs against the synthetic input. “Who authored Packet Relay?” returned Writer. “Who committed Packet Relay?” returned Integrator. Both carried the correct commit locator and distinct timestamps. “Who owned Packet Relay as of 2025?” returned no sources. No inference of historical ownership from a commit.
4. Missing authority, incomplete observation, removed lineage, missing inventory, changed generation, expiry, withdrawal, a replacement grant, superseding publication and an ungranted principal withheld evidence. Altered document metadata blocked publication. Existing FI-2 and source-identity regressions cover tenant boundaries. The separate ledger test denied missing authority, missing or stale edges, stale native revisions and publication, denied account contributor or relationship and withdrawn application grant.
5. The existing internal durable-fresh test separately exercised a synthetic ownership fact with explicit coverage, wrong-recipient refusal, valid claim, acknowledgement, replay denial and revocation. The public V3 request did not execute this ownership query. The inventory check is point-in-time, cannot establish provider coverage and cannot atomically bridge SQLAlchemy, the TIDE ledger and network dispatch. No staged test composes these into a genuine certificate.

## Regression evidence

- Full backend 252 passed, 5 skipped before adding the separate inventory preflight and extracting the existing edge formula. Final affected subset 50 passed, 2 skipped. After tightening the graph double to use the normalized edge, the three instrumented cases passed again. Counts overlap.
- Research verify_team.py --all 990 passed, 7 skipped, 2 strict expected failures. Includes five fresh AT01 lanes across 94 checkpoints, 470 comparisons. Oracle 3,241 passed. Q-C1 and C-02 remain red. No affected temporal claims, cross-source admission or guarded acceptance.
- Frontend 69 passed, 2 skipped on unchanged rerun after one five-second timeout in the existing chat follow-up test. Build passed. Live model, embedding and disposable Neo4j coverage remain unqualified.
- FI-2 compatibility ledger passed. Disposable SQLite upgrade 29 to 32 tables, injected failure rollback, replay and restoration passed. Loopback startup, CORS and unauthorized route checks passed. Private review preflight stopped at missing binding. No persistent server left running.
- No changes to the independent Oracle, frozen inputs, research results, release transaction, authorization rules or four C-09 guards. Provider worktree remains separate.

## Controlled measurements

Run python docs/fi3/measure.py from the root in the [FI-2 test environment](../fi2/README.md). Use --record only to replace the observation file. Instrumentation wraps the actual functions in a disposable test process and retains timings only. Ranges below are raw minima and maxima in milliseconds. Nested stages overlap. TestClient times include in-process request handling and exclude browser and network overhead.

|Stage|n|ms|
|---|---:|---:|
|Fixture sync including publication|3|76.425–268.981|
|Indexing|3|53.524–240.778|
|Vector readback|3|2.090–2.241|
|Finish publication|3|2.419–3.764|
|Successful inventory checks|2|6.744–8.285|
|V3 clause compilation|4|0.069–1.730|
|Cited chat|3|67.673–79.676|
|Separate fresh evaluation|2|0.082–0.095|
|Separate seal|2|5.172–5.652|
|Authorized claim invocation including refusal|2|4.425–11.829|

Three-test run wall 10.016 s and process CPU 9.219 s. Process lifetime peak working set 196,562,944 bytes. No language model invoked, zero LLM tokens. Provider acquisition latency unavailable. No genuine timings or Graphiti comparison inferred.

## Startup and decision

The independent local smoke check uses python docs/fi2/smoke.py in the FI-2 test shell. For private read-only fixture review only, after separate authorization and provisioning per [local review](../local-v3-review.md), run in CMD from the worktree root

~~~cmd
start-backend.cmd --review-v3 --check
start-backend.cmd --review-v3
~~~

In a second CMD window run start-frontend.cmd --review-v3 and open http://127.0.0.1:5174/login with backend http://127.0.0.1:8002. Neither backend/.local-workspace/review.json nor account.db exists here. Do not use fixture review for genuine ingestion. There is no qualified genuine V3 startup switch.

[Team acceptance requirements](../fi2/handover.md) remain in force. Arnold must close Q-C1 and C-02 and agree native reconstruction. Antony must deliver delegated current inventory, N-1 replacement ordering, transitive provenance and composite recipient-bound dispatch. Alen must independently validate identity and refusal vectors and confirm A1 ownership. Joint K-1, S-1, R-6, P-14, P-17 and C-17 decisions remain open. Preserve P's transactional _bound recheck. Production A1, guarded A3 and A4 remain disabled. A genuine pilot also needs a separately approved isolated account, repository, recipient, inventory and provider configuration, plus live graph and embedding qualification.
