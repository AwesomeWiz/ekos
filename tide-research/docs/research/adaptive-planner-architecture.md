# R2 · Experimental adaptive retrieval planner

R2 explores routing in an independently runnable research package, `tide-research/adaptive_planner`. The repository’s Phase 2 specifications establish the research direction. Full M1 and AT01 remain open, and production milestones require separate approval. [R1 retrieval notes](adaptive-retrieval-research-notes.md) · [AT01 readiness](../m1-5-at01-readiness.md)

## Specification and experimental choices

| Source requirement | R2 treatment |
| --- | --- |
| Master §9.1 requires validated typed interpretation, server-resolved identity and scoped, bounded adapters. TIDE §6 limits exact evaluation to the registered fragment. | Accept a trusted `Query` and the existing `BoundQuery`. The caller uses `bind_query` to validate a template independently of natural-language interpretation. The planner performs no text-to-query translation. Exact requests without a matching binding and resolved view are unsupported. |
| Master §9.2 starts with deterministic rules and explicit budgets, stops on sufficiency or exhaustion, and requires attribution and conflict handling. | Sort fixed per-route estimates, use a serial plan with a global deadline, reserve four cost dimensions and revisit unresolved evidence requirements. The fixture limits of four steps and 20 ranked items per adapter are research settings. Graph depth and database row limits remain future adapter obligations. |
| Master §11 and proposed C-06/C-17 require current authorization through dispatch. TIDE §6–8 requires certified scope and complete authorized witnesses from each exact route. | Require a trusted policy callback, validate the entire declared scope before planning/fetching, and recheck scope, sources and dependency references before handing off evidence. Fixture snapshots test reuse of the existing evaluator and its types. The fixture callback has no atomic dispatch seal. |
| Master AT04 covers routing, conflicts, unsupported queries, failure and stopping. | Executable fixture tests cover these behaviors and compare alternatives. AT04 and product integration await reviewed adapters, safety gates and real evaluation. |

[Master §9, §11, AT04 and §18](../../../docs/phase%202/AEKOS_Phase2_Master_Technical_Specification_v2.0.docx) · [TIDE §6–8](../../../docs/phase%202/TIDE_Technical_Research_Specification_v1.0.docx) · [Proposed contracts](../tide-shared-contracts-proposed-v1.md) · [Architecture reconciliation](../tide-architecture-review-r2.md)

## Typed boundaries

| Interface | Meaning |
| --- | --- |
| `Query` and `ExactBinding` | Request ID, original text, declared intent, entity references, answer kind, optional resolved `SnapshotPoint`, reasoning mode, named evidence needs by modality, authoritative `AuthorizationContext`, allowed resource scope, enabled routes and budget. An exact binding carries registered `BoundQuery`, expected snapshot ID and the relevant `MappingIdentity`. Reuses TIDE’s canonical `EntityId` and auth/temporal types. The trusted caller resolves selectors and aliases, certifies source scope and pins mapping independently of data returned. R2 represents a resolved point. The production port must also preserve the upstream selector modes. |
| `Strategy`, `Capability`, `Estimate` | Each installed adapter declares unique strategy ID, route, supported intents, reasoning modes, modalities and whether it accepts a resolved point. Eligibility is the intersection of these declarations with query requirements and enabled capabilities, with exact and ranked contracts gated separately. Estimate supplies comparable heuristic utility points and a resource reservation. Exceptions produce sanitized failure. |
| `Attempt`, `Batch` | An adapter receives the whole trusted request, requested evidence needs, allocation, deadline, scope predicate and cancellation/deadline checkpoint. It returns typed evidence, a native exact result or a recognized failure. An optional consumption report enables overrun detection. Adapters own prefiltering and cooperative limits. Executors must receive only evidence within permitted tenant and source scope. |
| `Evidence` | Versioned evidence identifier and source reference, source locator, modality from its named requirement, canonical fixture claim value, strategy ID, optional provider-local relevance, resolved temporal point, policy context and typed fact dependencies. Deduplication uses versioned source and location plus claim and dependency identity. Different provenances remain distinct. Relevance is optional and used only to choose a stable representative for duplicate records. |
| `Plan`, `Step`, `Outcome` | Ordered steps with predecessor and fallback links, target needs and per-step allocation. Decisions contain eligibility reasons and scores for research inspection. Outcome distinguishes exact, heuristically sufficient, partial, missing, conflict, unsupported, unavailable, retrieval failure, denial, policy outage, budget exhaustion and cancellation. Absent or partial answers expose no evidence payload. Internal plans and event traces require restricted diagnostics. |

R2 carries native TIDE result objects unchanged. Ownership, List and Resolver keep their full rows, while Count keeps the exact distinct count and its issue-keyed witnesses. The handoff verifies query, resolved point, mapping, snapshot and authorization context, checks every witness’s fact/source references, and exempts exact evidence from ranked-result limits. Certification comes from the trusted fresh evaluator and its independently supplied fixture view. A generic claim of exactness or a populated ranked batch cannot certify complete coverage.

## Strategy catalogue

Every eligible path needs authorized source scope, bound execution and a safe handoff. The budget includes failed invocations as well as successful ones. Retry or fallback refers to another eligible route under the same contract, with denial and policy outage terminating the request.

| Strategy | Eligibility and evidence | Cost and quality drivers | Availability and failure path |
| --- | --- | --- | --- |
| Fresh exact | Registered ownership, List, Count and Resolver with certified data, scope, time and pinned workflow mapping where required. Native rows/count and all authorized witnesses. | Snapshot reads, temporal joins, enumeration and dispatch. Exact quality conditional on scope and visibility. | Existing evaluator over in-memory fixtures. Incomplete/failed view yields safe abstention unless another certified exact path is eligible. |
| Validated TIDE reuse | Same exact contract, complete reusable evidence, verified guards and time/policy fences from A3. | Validation, witness rechecks, decode and fresh fallback after rejection. Use R1 accounting for cost estimates. | Explicitly unavailable. The registry rejects a reuse adapter. Future use falls back to certified fresh evaluation on miss, stale/dirty evidence or unavailable validation. |
| Temporal graph | Supported point or historical range, certified time and coverage, tenant and edge/node ACL. Versioned path and source references. | Traversal depth, degree, output count and historical scope; relevance to time-sensitive paths depends on index coverage. | Unavailable. Allow another historical route only if it honors the same contract, otherwise abstain. |
| Vector | Semantic or exploratory text requests with authorized index and source lineage. Versioned passages. | Embedding, index probes and optional rerank. Stronger semantic coverage is a hypothesis on paraphrases. | Scripted only. Eligible lexical or graph-based evidence may supplement or replace an empty/failing result. |
| BM25 | Literal terms, identifiers and lexical text with prefiltered scope. Versioned passages and locators. | Postings and filter cost. Coverage depends on tokenization and vocabulary. | Scripted only. May try an eligible semantic route or abstain. |
| Visual document | Page/image/diagram needs with authorized original or derivative and verified region locators. | Image features, OCR, rendering, inference and vector index size. Quality depends on page/region localization and visual fidelity. | Unavailable. OCR/text can serve a compatible text requirement. A mandatory visual need stays unfulfilled. |
| Multi-hop graph | Declared dependency or cross-source goal, bounded traversal, authorized intermediate nodes and edges. Path evidence with versioned provenance. | Graph fanout, depth and scope check cost. Supports paths represented in the graph. | Scripted only. Missing graph requirements cause partial or missing status unless another eligible graph route covers them. |
| Structured database | Allowlisted read-only template, mapped schema, time and row scope enforced, scoped provenance. | Plan and row count, joins, timeout, locator assembly. Contract determines aggregation quality. | Unavailable. A future exact database bridge requires proof of equivalence and full witnesses. No arbitrary SQL or implicit semantic fallback. |
| GraphRAG control | Authorized cross-document or semantic text with verifiable sources and scope for derived context. | Context assembly, graph/index work and generation costs where used. Quality must be measured using source-grounded judgments. | Scripted control distinct from Phase 1. A failed retrieval can fall back to eligible evidence paths within budget. |

[R1 cost model](a4-cost-model.md) · [R1 witness obligations](a4-correctness-obligations.md)

## Execution and evidence sufficiency

```text
Check cancellation, deadline and current request authorization
Validate the trusted query contract and enumerate eligible capabilities
Estimate eligible strategies and sort by score, then stable strategy ID
For each bounded step, request only its still-uncovered evidence needs
    Recheck authorization and reserve resources before fetching
    Validate returned lineage, context and budget reports
    Return an intact certified exact result, or update ranked evidence coverage
    Stop safely on conflict, denial, cancellation or exhausted budget
    Use the next eligible step after missing evidence or a retryable failure
Abstain if uncovered evidence remains after all allowed steps
```

Approximate coverage uses a named need plus modality and a normalized *fixture value*. Conflicting values for the same need among observed items force abstention. Coverage does not test whether claims are true, infer entailment, or search for contradictions in skipped routes. A hybrid plan can combine text and path evidence only when both requirements are declared and a second eligible route can add the missing modality. The fixed-hybrid comparison deliberately invokes both eligible rankers in a stable order within budget and uses the same evidence gates. Rank fusion is a future decision. Reciprocal rank fusion combines ordinal lists through the sum of inverse rank offsets, which can avoid treating raw scores as comparable. It still requires authorized versioned identity, a ranking objective and held-out validation. [Original reciprocal rank fusion study](https://cormack.uwaterloo.ca/cormack/cormacksigir09-rrf.pdf)

Step and invocation caps are hard within the executor. Reservations cap the **configured** CPU, elapsed, token and inference allocations and are charged even on failure. A monotonic clock checks actual deadline before/after planning, calls and release; fixture adapters also check it within work. This synchronous research code cannot preempt a blocking or dishonest provider. A production worker needs enforceable deadlines, cancellation propagation and isolation, and actual per-provider resource meters. The policy callback assumes a trusted context and resource mapping. A production integration must enforce a single dispatch seal, covering validity/coverage, source access and policy at handoff. Exposing trace details or sending evidence to a model needs its own authorization.

## Product integration dependencies

- **Abhishikth** owns the planner, canonical TIDE binding and B0. Agree on request classes, rubric and metrics before tuning, and sign off on the interface and exact-or-abstain behavior. Model inference and generated answers remain a separate measured stage.
- **Arnold** supplies certified ledger views and points, typed temporal graph paths, scoped coverage and stable versioned source locators. A structured database adapter needs allowlisted templates, enforced row scope, deadlines and a clear agreement on temporal/provenance semantics.
- **Alen** supplies the independent TIDE oracle and multimedia retrieval/locators with index versions and evidence lineage. Validate visual and OCR controls on the same authorized pages, and measure retrieval independently from inference.
- **Antony** supplies trusted identity/scope, a current resource/provenance policy and dispatch seal. Test revocation, mixed views, inaccessible locators, ambiguous permissions and safe error projection. Jointly approve any product-facing diagnostic fields.
- **Phase 1 GraphRAG** remains the frozen B1 system. The existing chat path uses authorized connector retrieval, repository-scoped graph context for contributor queries, then Ollama generation. Its BGE embedding, vector/graph retrieval and LLM interfaces do not provide the new strategy contracts or a TIDE seal by themselves. A future wrapper requires a reviewed scope and equivalent evidence and inference measurement.
- **Future agentic workflows** may submit bounded, trusted read requests and consume sealed evidence. An agent cannot assign its own scope, privileges or action approval. Action execution and publication require their own gates in the master’s agent and security workstreams.

[Phase 1 chat path](../../../backend/api/chat.py) · [Retrieval interface](../../../backend/services/retrieval_service.py) · [Graph context boundary](../../../backend/services/graph_context_service.py) · [Embedding interface](../../../backend/embeddings/bge_embeddings.py) · [Model interface](../../../backend/llm/ollama_service.py)

Architecture review should approve the request and evidence schemas, versioned locator and dependency identities, real route capability/coverage declarations, policy seal, resource accounting and serving limits, fixed comparator definitions, sufficiency and conflict rules, and the criteria for any learned router. Full M1/AT01, later integration authorization and adapter-specific acceptance remain prerequisites for production work. [Mathematics and evaluation protocol](adaptive-planner-evaluation.md)
