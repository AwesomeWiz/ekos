# AEKOS Phase 2 master implementation 3

24 December 2026 · Local consolidation · **GO for controlled engineering review. NO-GO for enterprise deployment, distributed inference and publication without approval.**

Branch feature/abhishikth-phase2-intelligence-consolidation at cba5c77d64f338ef272a6f15b5e5566ca494149b in D:\PROJECTS\EKOS. Origin https://github.com/AwesomeWiz/ekos.git. No staging, commit, merge or push. No guide access changes, grant renewal, live connector sync or production activation. [Ledger with reproduction commands and failures](v3-task3-progress-ledger.md) · [Owner matrix and connector acceptance](v3-final-integration-handover.md) · [Updated contracts](knowledge-execution-contracts.md) · [Inventory and hashes](../../benchmarks/task3/manifest.json).

## Work-package decisions

Controlled qualification means executed local synthetic cases with specified checks. No new capability has independent review or production qualification.

| WP | Evidence and decision |
|---|---|
|0|Verified prior 78-file checkpoint and 34-path Task 2 delta. GO for recovery from the 105-file checkpoint.|
|1|Fetched branches unchanged. GO for proposal review. NO-GO joint closure. The handover records exact heads, recommendations, test obligations and connector gaps.|
|2|GO for isolated eligible partitions, updates, stale rejection and restart rebuild. NO-GO for persistent cross-user reuse.|
|3|GO for controlled workload selection. No A4 or durable installation.|
|4|GO for simple paths and conservative refusal. NO-GO general diagram understanding.|
|5–7|GO for CPU smoke and scheduling experiments. NO-GO live remote, vision and enterprise model dispatch.|
|8–10|GO for bounded read-only R6/R7 investigation, deterministic sections and document composition. Historical comparison is a delivered-fixture experiment only. NO-GO unrestricted agents, causal inference or model-written analysis.|
|11|GO for internal traces, rejection and safe rebuild. NO-GO durable workflow resumption or distributed fencing.|
|12|GO for isolated authenticated FastAPI and React fixture tests. NO-GO default activation.|
|13|GO for paired descriptive results. NO-GO independent or superiority claims.|
|14|Local regression and handover. Hosted CI has not run. Review the publication plan before staging.|

## Architecture and trust

backend/api/chat.py retains require_knowledge_read, demo and development guards and default-off AEKOS_KNOWLEDGE_V3. backend/services/knowledge_chat.py acquires the current principal-bound FixtureProvider snapshot. Its complete inventory, manifest, publication, grant generation, projection, expiry and transitive contributor checks precede selection. A failed workflow yields neutral withholding. No remote or semantic fallback. Application state has no new production provider. This relies on a trusted, already filtered issuer that knows every contributing edge. The application rechecks immediately before return. Revocation between check and actual network delivery remains possible.

The new enterprise_workflows/knowledge.py uses the existing R7 registry and R6 runtime. An explicit goal selects finite read capabilities and a replay verifier. There is one proposal, up to three reads and a verifier, a two-second cooperative runtime and zero external writes or inference calls. Failed steps cannot release partial results. Claims use cited observed fields, exact document quotes, calculations and explicit directed dependencies. Untrusted text cannot issue commands. Detailed mode adds sections, concise mode shortens coverage and excerpts. Replay is a consistency check, not independent semantic adjudication. Evidence counts are internal. The UI displays cited references and coverage only. No arbitrary Markdown, live progress feed or unrestricted preview was added.

## A · Index lifecycle

intelligence/view_lifecycle.py reuses EligibleIndex with a full immutable tuple from a trusted issuer. A single synchronized partition binds the authorization context, tenant, source, publication, revision, grant, schema, extractor and construction UUID. Current checks wrap publication and lookup. Incremental refresh compares the full inventory, shallow copies dictionaries and replaces only affected postings and observation groups. This retains O(n) comparison and allocation costs. Withdrawal drops the slot. Restart rebuilds under fresh eligibility. The experiment caps rows at 100,000 and serialized payload at 64 million characters. The 4,096-item application fixture bound remains unchanged. Existing projection stores lack a certified cross-request eligible generation. No new database or global alias table was introduced.

All timings below in ms from benchmarks/task3/scale.json. Capture means preparing prefiltered immutable items. Peak is traced index allocation on a separate build. Warm is 100 lookups averaged. Break-even rounds build / (scan minus warm) upward, assuming equal capture, unchanged eligibility and no updates.

| Rows | Capture | Build | Scan | First lookup | Warm | Rebuild after withdrawal | Peak MB | Queries |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|100|4.29|8.85|0.856|0.087|0.050|11.52|0.20|11|
|1,000|44.16|113.79|8.29|0.096|0.048|108.86|1.98|14|
|10,000|557.67|1097.48|81.08|0.168|0.048|1095.61|21.80|14|
|100,000|5399.50|14168.25|1073.16|0.210|0.066|12231.86|226.20|14|

At 100k the update plus lookup cost 391.91, 439.79 and 4689.70 ms for 1, 10 and 25,000 changed rows. Each cycle must save more scan time than both construction and cumulative updates. Frequent publication or grant replacement can erase the advantage.

Separate recovery.json includes compilation, candidate selection, exact V3 field execution, verification and recheck. The one-record change switches the expected author. Each approach uses a complete synthetic source. No HTTP, provider ACL acquisition or vector search is included.

| Rows | Snapshot | Scan | Rebuild per request | Reuse | Update and query |
|---:|---:|---:|---:|---:|---:|
|100|7.93|5.49|16.64|1.72|2.32|
|1,000|68.37|13.81|145.24|1.68|7.51|
|10,000|949.13|139.82|1700.33|1.91|38.59|
|100,000|7899.64|1348.09|18730.44|2.04|463.74|

## B · Maintenance

intelligence/maintenance_policy.py uses the existing MaintenanceTurn. The selector computes reverse closure, weights alternatives, includes leaf scans, link overhead and a caller-supplied update-to-query cost term. It rebuilds on topology change, revalidates affected alternatives and withholds stale input. Shared dependencies amplify changes. It does not authenticate the caller's workload estimates. Estimates affect cost only.

Eight disjoint 128-leaf partitions with 96 steps each preserve the existing per-graph bound. Seven events cover corrections, repetition, bursts, dense changes, withdrawal, restoration and publication. All 56 comparisons matched full evaluation. Zero observed missed invalidations and 1,392 unchanged outputs rechecked. Full, selective and adaptive totals were 124.92, 109.87 and 121.16 ms. The heuristic selected 40 alternative revalidations and 16 full runs. Sparse correction averaged 2.68 ms adaptive versus 3.11 full. Dense averaged 2.58 versus 2.09 full. The heuristic predicted 0.224 ms selective on correction versus 1.408 full. The observed selective mean was 2.81 ms. Estimates omit substantial graph and interpreter costs. Peak traced workload allocation was 4.20 MB. These are synthetic operator costs. No optimality or universal improvement is established.

## C · Geometry

Reproduced the original transfer result before edits and again after. intelligence/diagram_structure.py now follows bounded continuous multi-line paths in one native primitive, checks segment usage and maps subsegments back to the original primitive ID. New authored development pages yielded 4/4 labelled nodes on the two answerable pages, 2/2 connections with the expected forward or undirected classification, and two appropriate refusals for a gap and branch. No unsupported released connection observed. This is a small development test.

The separate transfer generator remains unchanged. Of 14 pages, ten passed mapping and four lacked complete native mappings. Verified structural coverage remains **0/14**. Precision and direction accuracy for released transfer answers are undefined. No released edges means no measured evidence of transfer correctness.

| Pages | Reason for withholding |
|---|---|
|Vector 1|Dashed tier frames, nested nodes, repeated Service labels, filled arrowheads and multi-leg shafts.|
|Vector 2, 4|Missing mappings on UML tabs, arc and label layout or ER compartments and cardinality marks. No fabricated locators.|
|Vector 3|Rounded shapes, diamond, filled heads, branch labels and return loop.|
|Vector 5, 6|Cloud, circle and compound paths or cubic loops, degenerate segments and ambiguous endpoints.|
|Vector 7, 8|Incomplete mappings plus unevaluated layers, transparency or clipping.|
|Vector 9, 10|Rotation and fragmented rotated text, or crop with out-of-view primitives and incomplete labels.|
|Raster 1–2 and mixed 1–2|No vector nodes or incomplete raster-to-overlay visibility and ownership.|

Diagnostic candidates.json scores three already inspected vector pages. Closed-shape label candidates matched 14/15 predictions and 14/14 hand annotations. A surrounding frame duplicated Database. Axis and triangle matching recovered 8/8 directed label pairs with no additional predictions. These labels cannot disambiguate identical nodes. This intentionally excludes non-arrow links. No candidate is admitted to chat. Arnold must supply complete mapping, visibility and stable identity before broader acceptance.

## D · Placement and execution

model_runtime/placement.py ranks pinned R4 descriptors after hard synthetic classification, operation, schema, deadline, load, memory, expiry, identity and quantization checks. Receipt matching, cooperative cancellation, a 4,096-entry session replay limit and one connection-error fallback are controlled in-process mechanisms. Trusted pins and telemetry are assumed. There is no remote client in the scheduler. Test doubles exercise both text and vision admission. Existing qualification transport retains HTTPS, client identity and allowlist requirements. Deterministic work stays local.

| Simulated policy | Accepted of 120 | Mean queue ms | Mean accepted latency ms | Tasks/s |
|---|---:|---:|---:|---:|
|Static|107|600.56|859.72|5.40|
|Round robin|114|497.89|744.91|5.89|
|Capability/residency|107|600.56|859.72|5.40|
|Load|120|35.00|266.67|6.67|
|Cost|120|66.75|233.25|6.67|

Event-time simulation uses invented service times, admission deadlines and periodic outages. Cost placement had simulated busy fractions 0.425 and 0.685. Average simulated load cost 8.33 ms. Host harness overhead was 66–72 microseconds per generated job including construction. No live network measurement or model sharding.

Actual CPU-only loopback qualification through QualificationAdapter verified Ollama 0.40.25, Qwen3:1.7b Q4_K_M and the full digest in local.json. Two fixed TEST probes succeeded. End-to-end including placement and probe measured 7875 and 500 ms. Provider load measured 5989.6 and 11.8 ms. Both reported 22 input and 2 output tokens. First token was unmeasured. The budget is a configured envelope, not a physical memory measurement. The temporary listener closed and the existing Ollama process remained. No vision, remote, general explanation or enterprise model qualification.

## E · Workflows and matched comparisons

comparison.json measures six authored goals. The fixed control uses the same eligible snapshot, operators and evidence limits, consuming each section once. The R6 path adds registered capability checks, replay and composition. Both matched four expected positive locator sets and value fragments and withheld two unavailable goals. Mean positive elapsed time was 2.29 ms fixed and 4.74 ms workflow. This scores source sets and required fragments, not fixed-path citation formatting or human readability. No model calls or tokens. Incident ordering uses offset-aware observed times. Completion requires a recorded status. Impact and onboarding use explicit reverse links to a commit representing a component, plus documentation excerpts. The fifth workflow combined exact PDF arithmetic and geometry in the focused suite. The sixth, a historical audit, compared already claimed AT01 fixture results only. At effective 10 January 2026 the recorded owner changed from synthetic:alice at epoch 4 to synthetic:bob at epoch 5 with a corresponding revision change. No composite historical chat release.

Offline CPU BGE was rerun from the existing cached model snapshot. Top-three mean source recall on answerable cases was 60.67% vector, 85% lexical, 85% in-memory graph-assisted, 84% reciprocal-rank hybrid and 91% question-prefix routing. The latter is a simple routing control. No full GraphRAG experiment. The runner encoded query and records together. Embedding time is separate from ranking and reasoning. The paired replay uses cached candidate IDs only for recall. All five retrieval controls receive the same complete eligible catalog for reasoning, making their answer stage identical by design. The eager, progressive and indexed V3 controls also matched 150/150 including 50 correct releases with exact citation sets and 100 appropriate non-releases. Zero observed incorrect releases, false abstentions, unsupported flags or out-of-scope citations. Indexed mode narrows exact lookup only after checking complete postings, otherwise using the full engine. Paired 15-scenario bootstrap indexed minus eager yielded 0 with descriptive 95% interval [0,0]. No inference about new scenarios or downstream retrieval superiority follows. The scoring rule checks literal fragments, status and citation sets.

## F · Real application lifecycle

The isolated Edge browser used the existing React client, FastAPI authentication, a temporary SQLite user and a synthetic FixtureProvider. The final instrumented run in lifecycle.json measured 439.49 ms for login. Browser submit through rendered answer took 297.96 ms for author and 140.05 ms for the committer follow-up. Impact, detailed research, incident and progress took 144.83, 106.60, 101.75 and 111.88 ms with three cited references each. Expired authority returned zero sources in 95.81 ms. The initial run is retained in browser.json. No demo grant was issued.

For impact the server took 22.57 ms including ingress and authentication 9.14, snapshot 0.71, workflow 10.90 and final source construction and recheck 0.43. Planning within workflow was 2.68 ms including 0.08 ms entity binding. R6 read and verification timings use a coarse clock on this host. Some substeps read zero or 16 ms despite a smaller enclosing high-resolution duration. Do not sum or interpret these as accurate per-tool measurements. Frontend timings include Playwright waits. Only the isolated FastAPI tests exercised PDF delivery. The browser never contacted a real provider.

## G · Failure and recovery

recovery.json records withholding during concurrent snapshot rotation, issuer failure, interrupted publication, restart with stale token, source replacement, authority expiry, simulated timeout, unavailable workers and cancellation. Clean rebuild and subsequent worker success were checked. No busy slots remained. There is no durable resume, cross-host replay protection, multi-store transaction or atomic enterprise revocation. Detailed answer readability and user interpretation require independent assessment.

## Regression evidence

| Final check | Result |
|---|---|
| Backend | 231 passed, 5 opt-in skips, 2 warnings, 231.11 s |
| Frontend | 60 passed, 2 skipped, 47.61 s. TypeScript and Vite production build passed. |
| Research with --all | 891 passed, 7 skipped, one warning, 311.30 s |
| Independent Oracle | 3,241 passed in 133.36 s |
| Strict fresh AT01 | 94 × 5 comparisons included in research, 470/470. No guarded acceptance. |
| Focused Task 3 | 29 passed, also covered by research. Frozen inventory check passed separately and within research. |
| Pinned extraction and coverage | 77 and 23 passed respectively. Coverage includes two defect characterizations. |
| Frozen V2 and V3 | 180/180 and 150/150. Task 2 scratch replay matched all eight groups after excluding timings and allocation counters, plus the refusal list. |

Do not add overlapping totals. The research skips require disposable Neo4j (four) or explicitly admitted live models (three). Backend skips require live model, BGE or Neo4j opt-ins. Frontend skips are opt-in live checks. Separate offline BGE, browser and loopback probes have narrower coverage. The first research run caught a change to the protected R7 enum. The final design uses the original registry unchanged. See the ledger for failure history.

## Publication review

The original local acceptance above predates publication approval. The reviewed archive contained 134 files, SHA-256 b3ca0f65f852dc714248348cc204233a271f43b962b2bcb03788956a0d3e51da. The publication inventory adds one .gitattributes change to preserve manifest-bound bytes across Git checkouts. Total 135 paths, 11 modified relative to baseline and 124 new. The Task 3 manifest records Git blob content SHA-256 values, excluding its own digest. For local verification read each path with git show HEAD:<path> in binary mode.

Removed trailing spaces from benchmarks/adaptive/consolidation-measured/summary.md and docs/research/phase2-integration-dependency-map.md. Updated publication documentation and the current manifest. No change to measurements, source logic or tests relative to final acceptance. The historical Task 2 snapshot is reproducible at 93cedfcc6969dace777682517b927f429896417a with all 30 hashes. Its diagram_structure.py is intentionally superseded by the reviewed polyline extension in the next commit. All 70 focused publication tests passed. Existing test login defaults are synthetic fixtures. No new secrets, model weights, private endpoint settings or databases were identified.

The five commits group canonical evidence and conversation, typed V3 execution, Task 2 temporal and physical execution, controlled application workflows and hardware placement, then qualification evidence and documentation. The original guide review, frontend handover and December 20 architecture audit remain excluded. The repository workflow runs python verify_team.py without --all. Check the GitHub Actions run for the published SHA separately. Production admission remains closed.

## Acceptance checklist and remaining work

- [x] Local branch, recovery checkpoint and pinned owners reviewed. No guide, protected fixture, release-gate or production changes.
- [x] Lifecycle, maintenance, geometry, scheduling, workflow, synthetic application and failure experiments executed.
- [ ] Independently label unseen pages and workflows. Repeat paired measurements on a quiet host with fine-grained runtime clocks and additional concurrency and memory pressure. Compare actual connector-backed graph retrieval only with authorized test infrastructure.
- [ ] Extend the synthetic historical recipient analysis to a registered workflow only after a composite claim contract. Keep the current historical harness isolated.
- [ ] Add a certified issuer before cross-request application indexing, qualify physical memory limits and admission freshness, and validate node-bound remote receipts against real approved infrastructure. No real worker dispatcher has been installed.
- [ ] Close the [owner matrix](v3-final-integration-handover.md), including wildcard coverage, protected guard migration, proof and release requirements. No further architecture expansion is recommended.
