# AEKOS Phase 2 — Unified adaptive intelligence and retrieval integration

## 1. Baseline and architecture alignment

Development began from the verified published live-model commit `517d18293b951fdf7889d5f446f712f569796647` on the isolated branch `feature/abhishikth-unified-adaptive-intelligence`. The team remote was checked directly. The separately maintained architecture-readiness audit is outside the change inventory.

The implementation builds on the existing application and the R2–R8 research architecture:

| Existing component | Integration and retained boundary |
| --- | --- |
| R2 `adaptive_planner.contracts`, `planner.Planner` | The actual permitted graph/vector strategies enter the existing eligibility, reservation, ordering, missing-evidence and conflict machinery. The native durable exact path already uses this planner. |
| R3 `benchmarks/adaptive` | Prior scripted comparators and independently labeled cases inform eligibility and measurement design. Their frozen results remain independent of the new measured pilot. |
| R4 `model_runtime`, `model_runtime/live_local.py`, `benchmarks/models` | The qualified Qwen identity and strict schema validation, token/time bounds and BGE adapter are reused. |
| R5 `multimodal_reasoning.contracts`, `pipeline.Engine`, `structured.diagram_path` | Typed reviewed text observations, native one-hop relationship diagrams, source references, locators and deterministic claim verification. |
| R6 `agent_runtime`, `intelligence/entry.py` | Existing bounded read and verification DAG, required permissions, budgets, current policy checks, cancellation and result admission. |
| R7 `enterprise_workflows` | The existing registered read-only workflow and report contracts remain available. A bounded, predeclared hybrid investigation is included. Full enterprise workflows with certified temporal path coverage and durable reports remain a subsequent milestone. |
| R8 `intelligence/durable_fresh.py`, `intelligence/live_text.py`, `intelligence/inference.py` | Exact execution and C-17 sealing remain unchanged. Application lanes require source-grant binding. The existing R8 draft-review function runs only after verified evidence is available. |
| Application `api/chat.py`, `api/search.py`, `api/graph.py` | The legacy public application paths are unchanged. The new entry is explicitly internal. It shares authenticated identity and canonical source grant helpers, and uses Chroma/BGE and the existing Neo4j projection reader. |

The R2 planner, R5 contract, R6 runtime, frozen R8 entry and independent Oracle have no changes. The production A1 immutable bundle, A1-M0 decision register, C-09 guards and A4 protocols are unchanged.

## 2. Unified application entry and classification

`backend/services/adaptive_intelligence.py:UnifiedIntelligence` is a typed internal service. The trusted application caller installs a finite catalog of `CatalogEntry` values, each with a unique key and explicit phrases. A catalog entry has an independently bound exact query and resolved valid/transaction point, a ranked evidence request with its source grant and reviewed artifact bindings, or a declared unsupported family. Request text may select an existing entry only. It cannot set a principal, scope, native query parameters, temporal coordinates, authorized tools or release recipient.

```mermaid
flowchart TD
  R[Authenticated internal request] --> A[Trusted JWT and persisted principal]
  A --> C[Unique catalog alias and capability check]
  C --> Q[Qualified Qwen schema selector]
  Q --> X[Durable typed fresh TIDE]
  Q --> P[Authorized R2 planner]
  X --> L[Existing C-17 pending receipt and claim]
  P --> V[Canonical BGE and Chroma]
  P --> G[Native scoped Neo4j relationship]
  V --> E[R6 and R8 evidence admission]
  G --> E
  E --> F[R5 deterministic verification]
  F --> D[Bounded R4 draft review of cited text]
  D --> H[Rechecked internal typed answer]
  F --> H
```

`intelligence/live_text.py` now factors deterministic `match_intent` and strict `select_intent` out of the established `select_plan` path. Existing exact and workflow callers retain their typed results. `select_intent` receives only the already admitted matching option. It verifies the schema enum, digest-pinned model, usage, strict parsed value and agreement with the deterministic match. Classification verifies a controlled catalog selection. Open-domain learned classification remains unqualified. Ambiguous or unmatched wording abstains before contacting the model. The catalog is bounded to eight choices with bounded phrases. The query ID is bounded independently.

| Family | Eligible capability | Controlled outcome |
| --- | --- | --- |
| Exact structured | `FRESH`, existing B0 registry | Pre-bound `FreshRequest`. Existing durable receipt, claim and acknowledgment. |
| Historical exact | `FRESH` at trusted `SnapshotPoint` | Bitemporal B0 semantics. No invented history or point selection. |
| Semantic | `VECTOR`, current text lookup | Authorized scoped BGE candidates and reviewed R5 field observations. |
| Graph relationship | `GRAPH`, current one-hop lookup | Native `BELONGS_TO` commit-to-repository witness, endpoints and edge grant, R5 path proof. |
| Hybrid | `VECTOR` and `GRAPH` with distinct mandatory needs | Both capabilities must be present. R2 orders eligible operations and R5 verifies both claims. |
| Controlled investigation | Same bounded hybrid capabilities | Predeclared read/verify investigation. No arbitrary tool proposal or external write. |
| Document question | `VECTOR`, reviewed extracted text | Text source/locator verification. Structured table, OCR and visual extraction remain unavailable. |
| Visual | None | Explicit unsupported outcome, zero model or retrieval calls. |
| Ambiguous/unknown | None | Clarification required, zero model or retrieval calls. |
| Historical graph, unrestricted multi-hop or database query | None | Unqualified capability. Existing historical exact fragment remains available. |

The service selects the family and checks the authenticated scope and installed engines before requesting a model selector. No permissive route replaces a failed exact or historical request. `prepare_exact` exposes the existing trusted typed path independently of model availability. Receipt payloads are claimed and acknowledged only through `FreshQueryService` and the existing C-17 implementation. The complete native result and witness proof remain sealed in the durable release store. The public projected payload remains the existing rows and source citations.

## 3. Actual retrieval strategies and budgets

`ProjectionAuthority` in `backend/services/qualified_retrieval.py` shares the authenticated application/source-grant binding with the published vector-only lane. The `Neo4jService.get_github_evidence` method extends the existing scoped, read-only relationship query with bounded native edge keys and versioned relationship identifiers. The existing graph and chat output methods retain their previous behavior. All three records (edge and both endpoints) are filtered against the same canonical tenant, connector, source instance, repository, projection and granted native resource keys before retrieval. The application checks the actual returned edge ID, endpoint keys and kinds, relation, source instance and projection against the explicitly bound artifact. A mismatched witness fails closed.

The vector strategy calls `scoped_candidates` using the qualified embedding identity and normalized index, filters canonical candidates before ranking, validates hit payload and metadata, and admits only a reviewed binding. Retrieval labels represent named coverage needs. R5 determines the claim value and contradictions. Neither a relevance score nor a model-generated statement can establish exactness or a verified claim.

The registry limits eligible strategies to the modalities declared by the trusted request. In a hybrid request both graph and text are mandatory. Missing one produces an unavailable/insufficient outcome even when the other yields evidence. The normal R2 cost score uses explicit initial utility and reservation estimates. The pilot includes a trusted fixed-vector-first control with the same engines, mandatory needs, reservations and authorization. Its ordering ignores the cost score. The control is a trusted experimental configuration used only in the pilot.

| Component | Reservation / bounded operation |
| --- | --- |
| Classification | One schema-constrained call, at most 1,800 input and 32 output tokens, within common 30 s wall budget. |
| Vector | One Chroma search and one BGE query, at most 512 tokens, three hits, reservation 850 local process CPU ms / 650 elapsed ms. |
| Graph | At most six pre-bound native relationship IDs, read-only server query timeout bounded by remaining allocation, reservation 200 local process CPU ms / 700 elapsed ms. |
| R2 ranked request | At most two eligible invocations, bounded CPU estimates and 1,400 ms planner request window. Measured local process CPU and wall time are returned for reservation overrun checks. |
| R6 read/verify | One bound read tool plus one deterministic verification tool, one plan, no retries. Frozen per-tool window remains 1,500 ms. |
| Verified text draft | Existing `review_draft`, one 1,600 input / 64 output token lease, 8,000 context bytes, no repair, at most 8 seconds within the original wall budget. |
| Fresh exact | Existing independently bounded durable B0 path, with sufficient wall budget reserved before entry. |

The initial actual Neo4j query failed unavailable under the provisional 500 ms reservation. A direct isolated witness probe succeeded in about 544 ms, consistent with an insufficient first-query reservation. The original provider exception was not captured in the sanitized attempt. The pilot explicitly warms the graph query plan and records that setup cost. Vector and graph reservations are conservative experimental estimates informed by current measurements. They are distinct from measured local CPU/wall costs and exclude Neo4j server CPU. The R6 retrieval port charges configured CPU reservations and actual nested model usage where known. Failed or unknown provider usage is conservatively charged where the runtime can measure it. Synchronous library calls are cooperatively bounded and checked after return. They do not provide guaranteed OS-level preemption.

## 4. Evidence and synthesis interface

`EvidenceReference` is a typed application citation envelope. Its source is the existing `SourceReference` with version and native resource key, plus source instance, original roots, derivative, R5 locator, strategy, modality, verified claim state, extraction method, trust, time basis, optional temporal point and typed dependencies. `RankedBinding` consumes existing `Artifact`, `Requirement`, `Claim` and `ReadScope` types. The verified `Response` and evidence references are internal, excluded from ordinary representations. This is independent of the unresolved A1 evidence-bundle identity.

For actual graph evidence, `GraphBinding` constructs the explicitly approved local repository/commit mapping using `GitHubFixtureBinding`. The R5 `DiagramLocation` identifies the logical graph view and holds the native edge key. The artifact retains both endpoint roots. A `Path` claim is verified by the existing R5 deterministic path operation after the actual edge is retrieved. No graph coverage certificate or complete contributor enumeration is inferred.

Final acceptance tightens this controlled subset. The graph binding requires the raw source-instance token and its existing canonical escaped component to agree. Ambiguous connector encodings fail closed pending the team mapping decision. The current text lane accepts direct reviewed canonical projection sources only. An additional original root or derivative requires a separately certified extraction binding. All admitted source references must carry the granted resource key as source identity and the actual pinned projection as version. The typed interface retains the derivative and root fields for the future reviewed extraction pipeline, while the current lane refuses unbound lineage.

For text, R5 verifies the reviewed field observations, retaining citations to the native projection, source and locator. A later bounded model draft receives only the text artifacts cited by the supported deterministic result. It uses the existing R8 `review_draft` with an explicit bounded tool context, current grant, permissions, model identity and output validation. The draft is volatile and cannot determine a citation or override a verified value. The structured answer and source-backed explanation come from the deterministic R5 result. Graph-only claims are verified without sending diagram payloads to the text model.

The second live attempt showed that retrieval and admission could succeed while the draft exceeded the frozen R8 1.5-second verification-tool window on this shared low-memory host. The final integration keeps that frozen R8 window and performs the draft as a separate bounded, read-only review of verified citations inside the service's original total deadline. Draft failure withholds the entire answer. It does not return a silent semantic substitute. This stage has a separate explicit lease and usage record, while R6 accounts for the read and verification. `run_bound_question` is the shared safe entry for grant-bound lanes with or without an optional R8 draft. The prior live-model wrapper retains its behavior.

Contradictory, insufficient and failed R8 results produce explicit abstention statuses. The service checks the actual R8 terminal failure and `Response.status`, including abstained responses carrying diagnostic findings, before admitting a supported answer. No conflicting values are exposed as accepted findings. The controlled test covers contradictory reviewed assertions, foreign relationship metadata, partial hybrid retrieval, uncovered historical exact requests, model selection injection, cancellation, budget refusal and production gating.

## 5. Authorization and production boundary

- Authentication uses the existing `FreshQueryService._principal`, which validates the signed token, active user, current persisted role, tenant and controlled development mode. The model and caller-supplied text cannot change these values.
- Ranked scope is independently pinned to the exact current `ReadScope` (grant identity, expiry, publication, projection, native resources and source instance). Source authorization is checked before embedding, graph reading, artifact admission, R8 tool execution, draft admission and response handoff. A `GrantBoundLane` cannot execute through the unbound generic R8 entry. The final service performs another live grant check after verification and draft review.
- Authorization failures or inconsistent relationship/metadata bindings terminate the route. A provider unavailable result can only be considered under the original mandatory evidence contract. Omitted graph/vector capabilities cannot satisfy a hybrid need. Model-produced query selectors have schema constraints and deterministic catalog agreement.
- Existing C-17 exact recipient-bound release rules apply only to certified fresh exact execution. The semantic/graph/hybrid answer remains an internal controlled object. No public route, streaming endpoint, cache, external write tool or production release was added.
- The last successful local grant check immediately before the provider call is the controlled admission point. If a permission changes after that point, the already-admitted local request may have received evidence before cancellation. The subsequent checks withhold the answer. There is no atomic provider-side or multi-host admission fence, live provider ACL certification or certified semantic recipient-bound dispatch. These remain production blockers.
- Only aggregate metrics and case labels are exported. The actual model test inspects every prompt in memory for a foreign synthetic canary and confirms the retrieved injection instruction is present on the authorized path. No model-generated source key is accepted. Private prompts, database files, credentials and raw logs are excluded.

## 6. Multimodal and workflow readiness

| Capability | Current application acceptance | Remaining contract |
| --- | --- | --- |
| Extracted text | Reviewed README/document text with R5 `Page`, source version and extraction trust | Alen's trusted document revision, extraction and page/region binding. |
| Tables | Existing R5 `Table`, `Cells`, typed arithmetic and observations | Authorized extraction and cell provenance, verified units and completeness. Not routed by this current text/graph service. |
| Images and screenshots | Explicit unsupported family | Qualified visual model and actual evaluation, derivative lineage and region locators. |
| Diagram | Current native relationship diagram using explicit logical graph locators | Extracted document diagrams require real source-backed nodes/edges, root/derivative mapping and approval. No visual understanding is inferred. |
| Temporal evidence | Native B0 exact at fixed VT/TT with full proof retained by C-17 | Non-B0 temporal graph, certified coverage and native mapping remain unresolved. |
| Workflows | Predeclared hybrid read/verify investigation, typed verified response and reusable evidence/reference interfaces | R7 workflow integration, cross-source coverage, approved registered tools, aggregate leases, workflow authorization revalidation, report handoff and failure handling. |

Qwen3:1.7b remains a qualified text model only. No model download, external paid service, extraction pipeline duplication, production A1, guarded reuse or A4 implementation is introduced.

## 7. Controlled evaluation protocol

`backend/tests/test_adaptive_intelligence.py` includes deterministic security fixtures and an explicitly opt-in actual pilot. The development repository uses one native commit and reviewed revision `rev-7`. The held-out repository has a separate repository/native commit identity and `rev-8`. The exact ledger and owners are separate in each split. Each has two predeclared request phrasings, with the second split using held-out wording. The splits contain independently seeded synthetic data and predeclared catalog entries. Unseen free-form language and external enterprise adjudication remain future evaluation requirements. No model or threshold is trained on held-out results.

The same dataset, scope, truth labels, required claims and budgets are used for the cost-ordered hybrid and fixed vector-first control. Both must obtain graph and text evidence. A vector-only or graph-only hybrid ablation is classified unavailable because it cannot meet the complete request. The pilot also measures independently eligible vector-only and graph-only requests, historical/current exact, document text, bounded investigation and explicit unsupported visual. The comparator execution order is fixed and warm-up/caching effects are not randomized. This is a preliminary matched hybrid ordering check and a separate cross-family measurement, with no GraphRAG superiority claim.

The pilot records correctness, expected route order, authorized support precision/recall against known evidence IDs (coverage of cited relevant artifacts. No claim about general retrieval ranking relevance), source-backed claim counts, end-to-end internal service wall time, separate exact claim/ack time, classification and draft tokens, BGE query tokens, actual retrieval attempts, local process CPU/wall measurements and observed application-process RSS. The RSS is a sample after a case and excludes other server processes. Earlier R4 resource profiling remains the reference for model placement and VRAM. Costs are estimated reservations unless explicitly recorded as measured. Model outages, ambiguous wording, invalid bearer and revoked grant cases are recorded as abstentions.

Reproduction requires existing local dependencies, offline cached BGE weights, a cloud-disabled isolated Ollama server with the published qualified digest, and an explicitly disposable Neo4j endpoint. Use an isolated backend source export without `.env` or real connector credentials, a fresh SQLite URL and disposable Chroma paths. Set `AEKOS_LIVE_MODEL_PROFILE` to the qualification JSON, `AEKOS_LIVE_MODEL_URL`, `AEKOS_LIVE_BGE_PATH`, `AEKOS_DISPOSABLE_NEO4J_URI`, `AEKOS_DISPOSABLE_NEO4J_USER`, `AEKOS_DISPOSABLE_NEO4J_PASSWORD` and an ignored `AEKOS_UNIFIED_PILOT_OUTPUT`. Run `python -m pytest -q tests/test_adaptive_intelligence.py` from the isolated backend with the research package and installed dependencies on `PYTHONPATH`.

## 8. Measured acceptance and regression

The published qualification artifact supplies the Qwen3:1.7b Q4_K_M model pin (isolated manifest `0f45bae8cd2fec097cf09b400b078cf42388a1f5702f4058d2d6d641a09db46d`, runtime 0.40.22). The current pilot uses the installed model copied and hash-verified into a disposable runtime, cloud disabled, one loaded model and one generation slot, 2,048 context on the GTX 1650. The existing BGE model revision is `a5beb1e3e68b9ab74eb54cfd186867f64f240e1a`, CPU float32 and 768 normalized dimensions. Neo4j uses a fresh isolated copy of the installed 2026.11.0 distribution with loopback-only Bolt and generated fixture authentication. Current application databases, deployed services and credentials are left alone.

### Actual pilot outcomes

The [machine-readable evidence](../../benchmarks/adaptive/results/unified-application-pilot.json) contains the final measured cases, intermediate failures and security abstentions. Across both independent synthetic repository/ledger fixtures, all **18/18** labeled outcomes and expected route orders matched. This includes four durable exact claims, twelve verified ranked responses with 18 supported claims, and two correctly unsupported visual requests. The twelve ranked cases obtained 1.0 mean citation precision and recall against their predeclared evidence ID sets. All 22 native route calls were measured. The graph route is a one-hop proof despite the historical `multi_hop_graph` enum name.

| Adaptive-only family | Development service ms | Held-out service ms | Eligibility / result |
| --- | ---: | ---: | --- |
| Current exact | 7,258.9 | 5,064.8 | Fresh, verified recipient-bound claim |
| Historical exact | 6,468.5 | 5,146.7 | Fresh at prior valid time, verified recipient-bound claim |
| Semantic | 7,118.2 | 6,549.5 | Vector. Verified reviewed revision |
| Graph | 6,660.5 | 6,636.8 | Native one-hop relationship proof |
| Hybrid | 8,201.2 | 8,740.5 | Graph then vector. Both claims supported |
| Document text | 7,567.8 | 7,730.1 | Vector. Verified reviewed revision |
| Read-only investigation | 8,180.9 | 7,877.2 | Graph then vector. Both claims supported |
| Visual | 7.2 | 9.2 | Unsupported before model or retrieval |

The internal service timings include classification/model loading where applicable, authorization, retrieval, verification and any bounded draft. They exclude the subsequent exact recipient claim and acknowledgment, measured separately at 23.118–34.834 ms across four claims. Measured fresh preparation/sealing itself ranged from 127.708–144.817 ms. Classified model calls often reload the model after prior release of its keep-alive lease. Warm generation latency and provider throughput are measured separately in the R4 qualification.

| Route measurement | Calls | Min / median / max (ms) |
| --- | ---: | --- |
| Fresh typed preparation and sealing | 4 | 127.708 / 135.058 / 144.817 |
| BGE + authorized Chroma read | 10 | 157.175 / 173.847 / 290.221 |
| Native Neo4j relationship read | 8 | 24.952 / 26.690 / 40.809 |

Warm-up graph reads took 14.047 ms and 540.703 ms in development and held-out setup respectively, demonstrating that first-use cost matters. The application process maximum observed RSS (sampled after individual cases) was 1,005,285,376 bytes, about 959 MiB. The pilot records process CPU for every route and estimated workflow debits separately. Sixteen classifier calls consumed 1,378 input and 118 output tokens. Ten verified draft calls consumed 3,828 input and 232 output tokens. Ten BGE calls consumed 97 input tokens measured by its tokenizer. Both graph-only cases use deterministic R5 proof after classification and no draft. Neither visual request contacted the model. The actual model context observer saw all ten authorized draft prompts containing the injected instruction and no foreign-tenant canary.

Raw candidate relevance and verified evidence precision are different measures. Each of the ten vector searches returned three authorized candidates, with the one predeclared relevant reviewed artifact admitted. Raw vector precision@3 was 10/30 (0.3333), recall@3 was 10/10 (1.0). Each of the eight pre-bound native graph reads returned its one expected relationship (8/8 precision and recall within the targeted-key contract). Open-ended graph retrieval quality remains unmeasured. Verified citation precision/recall was 1.0 across all twelve ranked answers.

### Matched hybrid control

| Split | Adaptive graph-first service / retrieval ms | Fixed vector-first service / retrieval ms | Citation precision / recall |
| --- | ---: | ---: | --- |
| Development | 8,201.2 / 266.511 | 7,655.0 / 202.937 | 1.0 / 1.0 for both |
| Held-out | 8,740.5 / 265.768 | 8,018.3 / 198.137 | 1.0 / 1.0 for both |

The fixed-order control was faster in both paired measurements. It ran after the adaptive requests and the workload was tiny, with warm-up and variable model loading effects. Route superiority and stable latency gains remain unestablished. The control shares the same graph/vector evidence contract. GraphRAG is outside this pilot. Before broader comparative claims, use larger independent corpora, randomized/interleaved ordering, multiple repetitions, identical authority and capability budgets, externally adjudicated relevance and separate provider/cold/warm timings.

The hybrid-without-graph and hybrid-without-vector controls declined before retrieval. The ambiguous request returned clarification required. The invalid bearer and withdrawn grant returned authorization denied. A genuinely unavailable model withheld the natural-language exact plan while the direct typed durable exact claim succeeded. A reviewed contradiction returned conflict without a released finding. The measured pilot does not establish enterprise coverage, unrestricted graph reasoning or learned query classification.

### Regression evidence

The first measured graph run failed closed on the 500 ms allocation, and a subsequent combined run failed closed on the frozen draft tool timeout after successful vector admission. These failures and corrective changes are in the machine-readable evidence. A separate conflict regression identified that R8 can return an abstained diagnostic `Response`. The final service explicitly rejects it as a successful answer. The final controlled routing/security suite passed, followed by the complete actual pilot with both real Neo4j canonical source tests.

The all-live backend run returned 208 passes and one timeout in the earlier milestone's actual `test_live_canonical_bge_r8_verified_draft` under concurrent Neo4j residency (259.94 s). After stopping the disposable graph process, both previous live-model tests passed in 36.55 s in the qualified isolated Ollama/BGE environment, covering the sole failed case. The original frozen R8 tool timeout and test assertions were preserved. The final index-compatibility precheck and SQL authority failure handling were added to reject incompatible configuration and unavailable grants before ranking. The standard backend regression tests these guards. The earlier live measurements use the same matching model/index profile and admitted grants.

| Suite / gate | Final evidence |
| --- | --- |
| Initial milestone standard backend | 204 passed, 5 opt-in skips, 103.24 s |
| Actual backend acceptance | 208 passed and 1 timed out in complete live run. 2/2 prior-model cases passed after isolated rerun. All five opt-in tests from the final standard run were exercised across those live runs. |
| Focused unified and prior grant tests | 7 passed, 1 live opt-in skip in 9.75 s. Included in standard regression |
| Selected research regression | 428 passed, 1 skipped in 101.82 s |
| Strict AT01 | Synthetic store/synthetic policy, real store/synthetic policy, synthetic store/real policy, real store/real policy and independent Oracle each 94/94, total 470/470 |
| R8 fixture integration and revocation | 28/28 and 12/12 matched |
| Research benchmark suites | R2/R3 planner and replay, R5 evidence, R6 agent, R7 enterprise, R8 tests included in research regression |
| Frontend | 58 passed, 2 opt-in live skips in 38.22 s. Unchanged public application |
| Frontend build | TypeScript and Vite passed, Vite 5.72 s, isolated output |
| Integrity | Frozen-input checks, existing policy closure and strict fresh comparisons passed. No protected tracked files changed |

The final standard backend skips are the new real unified pilot, the two previous live-model demonstrations and the two actual Neo4j tests, all measured separately as described. The only skip in the selected research run is the historical R4 Ollama test that lacks offline attestation. Actual cached BGE and qualified Qwen workflow intent checks executed. The existing Starlette/httpx test-client deprecation warning remains. The frontend two skips require a live authenticated application endpoint. The new service has no public route, so the normal frontend regression and isolated build are the applicable checks. The research suite includes the existing R3 fail-closed missing-model fixture. The measured unified pilot used actual local weights. Strict fresh results are not guarded acceptance.

After testing, both disposable loopback listeners were stopped, the model copy (1,359,300,865 bytes) and isolated Neo4j binary/data copy (353,908,506 bytes) removed, and its generated synthetic credential file deleted. The original installed Ollama service returned version 0.40.22, Q4_K_M and the unchanged original digest `8f68893c685c3ddff2aa3fffce2aa60a30bb2da65ca488b61fff134a4d1730e7`. The measured BGE weights checksum is `c7c1988aae201f80cf91a5dbbd5866409503b89dcaba877ca6dba7dd0a5167d7`. Only ignored synthetic test evidence/logs remain locally. Existing application databases, original model files, credentials and team research artifacts were preserved.

## 9. Final review and Arnold coordination (21 December 2026)

The final review fetched the current `phase-2-arnold` remote head, `551eeb38844446c53b4a90ba52b356f5d42e0a09`, without merging. The latest available requested documents at that commit were inspected directly from Git objects.

| Document | Git blob |
| --- | --- |
| `tide-research/docs/c17-integration-guide-arnold.md` | `53315817693593d3d197f200cccbae3a8975ef6e` |
| `tide-research/docs/source-identity-compatibility-arnold.md` | `cc328a3b1646f51ff5848699801052a18834ce1e` |
| `tide-research/docs/a1-m0-r2-decisions-arnold.md` | `258db4ad3c5ecd987970568392b5c14d9ff26839` |

The separately maintained architecture-readiness audit of 20 December was consulted as prior context. It identifies the same one-ledger C-17 boundary and unresolved live provider authorization, coverage partition and identity mapping work. The audit is retained unchanged. Arnold's owner responses are input to the cross-team contract review. No remaining owner decisions are finalized here.

| Coordination finding | Controlled acceptance impact | Required owner follow-up |
| --- | --- | --- |
| Private `guarded._prepare_fresh`, `_evaluate_fresh`, `_seal_fresh` | `intelligence/durable_fresh.py` intentionally uses the pinned existing implementation to run the native evaluator inside frozen R8. The unified code delegates via `FreshQueryService.prepare` and adds no private dependency. The current baseline fixes these interfaces. Cross-version stability remains open. | Antony and Abhishikth agree on a supported phased read/evaluate/seal API that preserves R8 and native evidence, or an approved public orchestration path. |
| Startup `recover()` absent | The controlled adapter has no production lifecycle or send queue. Dedicated fixtures claim and acknowledge. Existing `ReleaseStore.recover` handles abandoned claims explicitly, voids ambiguous sends by default, and keeps sealed recipient-bound work pending authenticated claims. Startup and periodic recovery are unimplemented application obligations, so crash-resilient service operation remains unqualified. | Abhishikth and Arnold define quiescent startup and worker lease/recovery; Antony verifies recipient-bound recovery and authority. |
| `authorized_claim(... authority_check=lambda: True)` | The `ReleaseStore._recheck` and `_bound` checks reacquire the exact certified authority inside the exclusive SQLite writer transaction, verify recipient, policy epoch/lineage, certification, proof binding, bytes and expiry. `claim_fresh` checks persisted application identity first. Ledger revocation and local account checks are distinct; the separate application SQL check does not serialize with that writer. The declared controlled dispatch linearization is the durable exclusive claim commit. A change between the two databases requires production synchronization. | Antony confirms the dispatch-time binding as authority of record and Abhishikth integrates synchronized application-role/provider revocation and an authorized dispatch hook. |
| LATEST known epoch | All unified fresh requests carry an explicitly bound `SnapshotPoint`. `Eligibility` defaults `latest=False`, `now_selector=False`; the user-facing current fixture is a fixed point, not a live latest selector. The pinned A3 path also checks head equality in its latest lease/binding, but no general latest or production admission contract is claimed. | Arnold and Antony reconcile same-view latest epoch checks, R-4 and seal/claim races before admitting LATEST requests. |
| Policy lineage rotation | Existing `ReleaseStore` checks committed lineage/epoch/certification and reacquires the binding. The controlled fixture uses one publisher and fixed authority, with existing explicit rotation and restore tests. Automatic rotation on changed upstream publisher or lineage is an unresolved production obligation. | Arnold and Antony implement N-1 trigger 3 on both policy-publication paths, ratify K-1d and test in the same writer transaction. |
| Q-C1 source-qualified registry partitions | No multi-repository temporal connector registration, cross-source unscoped history, reusable evidence or A1 installation is exercised. Development and held-out exact fixtures use separate ledgers with direct ownership coverage. Current-scope Neo4j/Chroma repositories remain separately keyed projections. | Abhishikth, Arnold and Alen resolve source-qualified registry partition definitions, migration, reader/certificate frontier and completeness conditions before production installation. |
| Source-instance translation | The actual graph witness is a current-state repository-qualified commit in one authenticated canonical binding. The final lane refuses connector encodings whose raw/escaped tokens disagree and refuses uncertified derivative lineage. No temporal equivalence, transfer, account equivalence, issue number fallback, Jira or host mapping is claimed. | Identity and ACL owners decide source instance encoding/equivalence, located-in history, transfers, account scope, schema rebinding, host and Jira mappings. |

These findings do not invalidate the tested controlled fixed-point, single-ledger exact claims or current canonical evidence reads. Automatic recovery, live publisher/account revocation synchronization, source-qualified temporal coverage, supported cross-branch contracts and atomic provider admission remain production blockers. This milestone does not modify `tide/guarded.py`, `tide/release.py`, actual policy publication or any teammate branch.

### Timeout diagnosis and operational envelope

The retained all-live isolated logs provide timing evidence for the previous milestone's unchanged 1,500 ms tool limit. At 06:59:09 local time, its model prewarm completed successfully (HTTP 200, 5.07 s). The subsequent draft used a warm model with a roughly 400-token prompt. After version/tags/show checks, `/api/chat` returned HTTP 500 after 1.47 s at 06:59:11. The test reported `Failure.TIMEOUT` and a withheld result. This was the draft call, following successful loading and warm-up. Ollama reported 1.1 GiB free host memory with 3.8 GiB free swap during the initial warm-up, and no successful terminal timing for the timed-out draft.

After the isolated Neo4j listener was stopped, the same prior live-model test prewarm completed (HTTP 200, 4.79 s). The draft returned HTTP 200 in 1.33 s at 07:01:33, followed by the identity re-probe, and the test passed. For this successful run the provider reported 1,124.95 ms prompt evaluation and 193.00 ms decoding for 385 and 10 tokens, respectively. Available host RAM before that warm-up was 1.6 GiB and free swap 5.2 GiB. The prompt size varied slightly between independently seeded test runs. The direct cause of the failed request is the existing deadline including transport and checks. Co-resident memory pressure and prompt processing variability plausibly contributed. The logs do not isolate CPU scheduling, paging or individual allocation costs, so a single hardware cause is unproven. There is no evidence of a cold load during the failed draft itself or a bypass of the deadline.

The measured unified application uses a separate bounded post-verification draft lease (maximum 8 seconds within its original 30-second deadline) while preserving the frozen 1.5-second R8 tool semantics and baseline tests. This is a declared application execution budget, with measured supported cases and explicit fail-closed outcomes, not a change to baseline or a general simultaneous-runtime performance guarantee. Co-resident Neo4j, BGE and Ollama operation on this 7.44 GiB / GTX 1650 host is qualified only for the measured controlled pilot. Legacy short-window live-model tests can time out under the observed contention. No empirical latency promise or concurrent-user capacity claim follows from these cases.

### Final live acceptance repetition

After adding the source provenance checks described above, the complete standard backend suite again passed (204 passed, five opt-in skips, 99.28 seconds). The five actual opt-in cases were then exercised together with freshly isolated Neo4j and Ollama copies. Four passed in the 168.48-second run: the complete unified pilot, the prior live exact test, and both real Neo4j projection and cross-store recovery tests. The prior live semantic test again failed at the unchanged 1,500 ms R8 deadline with `Failure.TIMEOUT` and a withheld result. After stopping the disposable Neo4j process, the two prior live-model cases both passed in 36.39 seconds. The failure is retained in the machine-readable evidence. Simultaneous legacy deadline qualification remains open.

The original pilot rows and paired measurements are preserved. Recomputing the denominators from those rows and the separate final repeat independently yielded the same 18/18 correct outcomes and strategy selections, four exact claims, two unsupported visual outcomes, 12 ranked responses with 18 supported claims, ten vector attempts, eight graph attempts and four exact invocations. The actual ranked citation sets had 1.0 precision and recall in each of the 12 cases. Vector precision@3 was 10/30 and recall@3 was 10/10. Each fixture has one predeclared relevant reviewed artifact per vector query. These are case-level metrics for controlled known bindings and synthetic ground truth, with separately seeded development and held-out repositories and ledgers. They do not measure open-domain intent selection, general enterprise relevance, or arbitrary graph traversal.

| Final repeat split | Adaptive service / retrieval ms | Fixed vector-first service / retrieval ms |
| --- | ---: | ---: |
| Development | 7,861.14 / 192.82 | 7,788.77 / 176.42 |
| Held-out | 7,418.72 / 260.32 | 8,003.51 / 249.46 |

The original fixed-first control was faster in both end-to-end pairs. In the repeat, fixed-first retrieval was faster in both splits and its end-to-end service was faster only on development. The small unrandomized measurements remain insufficient to establish stable latency improvement or superiority for either strategy. The workload, order and baseline deadline were preserved.

### Complete regression and integrity gates

The final review reran `python tide-research/verify_team.py --all` with strict AT01, the pinned isolated qualified Ollama profile and offline cached BGE. The full repository research suite passed **752 tests, five skipped in 219.67 seconds**. The four Neo4j research opt-ins require a throwaway graph configured through their separate test environment, and the fifth skip is the historical Ollama probe without offline attestation. The independent Oracle suite passed **3,241 tests in 112.39 seconds**. The earlier 428 passing research tests were a selected integration, planner, model, reasoning, agent, enterprise, benchmark, durable, AT01 and integrity set. The complete run also exercises the full core and remaining research suites, restoring the same scope and count as the published live-model baseline. All five strict fresh AT01 lanes ran with the explicit strict adapters and 94 frozen checkpoints per lane (470/470). These are fresh comparisons and provide no guarded acceptance claim.

The prior measured frontend run remains applicable: 58 passed, two live authenticated application opt-in skips, and successful TypeScript/Vite production build (5.72 seconds Vite). Frontend source and public routes are unchanged. Final standard backend, actual unified pilot and independently isolated prior model acceptance were repeated against the final code. The co-resident short-window failure remains explicitly reported. The applicable integrity tests and Git inventory check verify the Oracle, frozen AT01 data, historical research artifacts and four provisional C-09 guards are preserved. No production A1, guarded reuse or A4 changes were introduced.

The disposable Neo4j and Ollama test listeners were stopped, the repeated test model copy (1,359,300,865 bytes) and Neo4j copy (352,257,427 bytes) deleted, and its generated synthetic credential removed. The original Ollama service still reports version 0.40.22, Q4_K_M and digest `8f68893c685c3ddff2aa3fffce2aa60a30bb2da65ca488b61fff134a4d1730e7`. Original installed Ollama and existing databases/credentials remain intact. Ignored synthetic test evidence remains local.

## 10. Proposed commit inventory and decision gates

The expected inventory comprises the following seven paths, with the architecture-readiness audit excluded:

- `backend/graph/neo4j_service.py` — extend the existing read query with native bounded witness identifiers.
- `backend/services/qualified_retrieval.py` — share scope binding and vector artifact validation, distinguish unavailable projection execution.
- `backend/services/adaptive_intelligence.py` — typed unified service, actual planner integration, evidence references and verified draft review.
- `backend/tests/test_adaptive_intelligence.py` — controlled security tests and actual reproducible pilot.
- `tide-research/intelligence/live_text.py` — shared deterministic/model selector and optional bound evidence entry.
- `tide-research/benchmarks/adaptive/results/unified-application-pilot.json` — sanitized measured evidence.
- `tide-research/docs/research/unified-adaptive-intelligence.md` — this specification and acceptance report.

The final acceptance review covers exactly these seven paths for the authorized feature-branch publication. No merge is authorized. Production semantic/hybrid evidence dispatch, live enterprise provider certification, general visual/temporal graph models, complete workflow integration, production A1, guarded reuse and A4 remain separate decisions.

| Proposed next milestone | Decision | Acceptance conditions |
| --- | --- | --- |
| Controlled unified integration publication | GO | The explicit final acceptance authorization covers the reviewed seven-file milestone after the final regression and integrity gates pass. |
| Controlled workflow and document extraction integration | GO for design and bounded approved implementation | Consume the native R5 evidence interface, Alen's reviewed document/locator lineage, R7 registered read-only tools, aggregate budgets and separately verified handoff. |
| Larger matched comparative evaluation | GO for experimental design | Independently labeled held-out corpora, repeated interleaved cost/fixed and matched alternatives, equivalent scope/coverage/budgets, measured variability. |
| Public production intelligence and semantic/hybrid delivery | NO-GO | Certified live enterprise ACL synchronization, atomic model input admission and revocation semantics, recipient-bound release and production safety acceptance. |
| Native visual and temporal graph retrieval | NO-GO | Actual qualified visual model/extraction, certified temporal coverage and reviewed native mappings, measured verification. |
| Production A1, guarded reuse, A4 | NO-GO | Separate cross-team contract closure and approved experiment/implementation milestones. |
