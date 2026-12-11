# Adaptive retrieval research notes

Study whether simple routing rules can meet a request’s retrieval requirements at lower cost than a static route. This secondary work concerns path selection. A4 concerns whether to retain an exact evidence bundle under a hard budget. A4’s score cannot authorize a route and a semantic retrieval score cannot certify completeness for a typed TIDE query. [A4 specification](a4-research-design.md)

R2 develops this proposal into an isolated deterministic planner with a fixture replay and explicit integration gates. [Planner architecture](adaptive-planner-architecture.md) · [Mathematics and evaluation](adaptive-planner-evaluation.md)

## Eligibility before scoring

Characterize each request by required semantics, tenant/principal, available trusted mapping, certified temporal context, requested corpus and evidence modalities. Determine which routes can honor those requirements and verify that their output can be dispatched under current policy. Routes that surface results from indexes, embeddings or graph summaries must know their authorized source lineage and coverage. A multi-source summary can itself reveal restricted information. Require a validated visibility scope and freshness policy for the summary or exclude it. Rank with only request inputs and serving measurements available in the permitted context. Missing authorization or source coverage leads to an eligible fallback or an explicit abstention.

| Retrieval path | Eligible use and main tradeoff |
| --- | --- |
| Fresh exact evaluation | Supported canonical templates, exact counts, certified joins and full authorized derivations at the pinned read view. Usually the reference for rigid semantics. Witness work can dominate. [M1 evaluator](../m1-exact-evaluator.md) |
| TIDE evidence reuse | Same request contract when guarded, complete evidence can be certified and sealed. Include rejected validations and fallback in the route’s expected cost. [A4 correctness](a4-correctness-obligations.md) |
| Temporal graph retrieval | Version-aware relationship or path exploration with explicit validity and knowledge-time bounds. An exploratory graph path has no claim to complete TIDE semantics unless a certified adapter provides them. Graph fanout and historical window size drive cost. [Chronos](https://www.microsoft.com/en-us/research/publication/chronos-a-graph-engine-for-temporal-graph-analysis/) |
| BM25 | Lexical matching with terms, names, identifiers or error strings. Sparse token overlap is interpretable and can miss paraphrases or vocabulary changes. [The Probabilistic Relevance Framework](https://doi.org/10.1561/1500000019) |
| Vector retrieval | Paraphrase or semantic passage search using embedding similarity. Measure recall on aliases and exact identifiers and separately verify coverage, versions and permissions. [Dense Passage Retrieval](https://aclanthology.org/2020.emnlp-main.550/) |
| GraphRAG | Cross-document themes and relationships in an authorized corpus, using graph community summaries where available. Charge index and summary build, updates and inference. Match source scope for derived artifacts. [From Local to Global](https://arxiv.org/abs/2404.16130) |
| Multimodal retrieval | Visual or mixed evidence, such as plots, tables, diagrams and scanned pages, with stable page or region references to the permitted original. Compare text/OCR and image-based retrieval for fidelity, index size and cost. [ColPali conference paper](https://openreview.net/pdf?id=ogjBpZ8uSi) |
| Structured database query | A typed, parameterized query for a mapped schema and a certified scope, useful for filters and aggregations. To serve the exact TIDE contract the adapter must supply equivalent rows, counts, complete provenance and current-policy dispatch. Otherwise label its narrower output contract. [Proposed shared contracts](../tide-shared-contracts-proposed-v1.md) |

## Proposed interpretable objective

For request $x$ and certified context $c$, let $S(x,c)$ be the candidate routes that can satisfy the hard obligations. For routes where ranked evidence is permitted, choose by a calibrated estimate:

$$
a^*=\arg\max_{a\in S(x,c)}
\left[Q_{\mathrm{low}}(a,x,c)-\lambda_C\widehat C(a,x,c)
-\lambda_L\widehat L(a,x,c)\right].
$$

$Q_{\mathrm{low}}$ is a conservative, held-out calibrated quality estimate in the appropriate task class. $\widehat C$ is CPU ms including estimated fallbacks, and $\widehat L$ is elapsed ms including waits. Prices $\lambda_C,\lambda_L$ convert those costs into quality units. Alternatively select minimum expected CPU subject to a validated quality floor and latency bound, and report the cost/quality frontier to avoid arbitrary weights. Costs for indexing or refreshing routes belong in lifecycle accounting. Reflect missed coverage or uncertain quality in eligibility or estimated utility according to the contract.

For example, suppose two permitted narrative routes have quality estimates 0.82 and 0.87 with the same elapsed cost and expected CPU of 8 and 32 ms. In this hypothetical comparison, increasing the CPU price above $0.05/24$ quality units per CPU ms makes the cheaper route preferable. A quality floor of 0.85 permits only the second route. An exact request would enter a separate eligibility decision and use exact-equivalent alternatives or abstain. Estimated retrieval fidelity does not substitute for that certification.

$S(x,c)$ can be checked by deterministic rules. Separate explainable query characteristics such as a registered formal template, explicit clock language, literal identifiers, accepted source modality and corpus-wide summarization from permission metadata. Estimate path metrics by known request classes or matched offline replays. An experiment can record why a strategy qualified, what complexity/latency measurements ranked it, and which check led to fallback, with logs at permitted scope.

```text
Resolve the required semantics and certified access context
Construct the eligible routes for that contract
For an exact request, choose a certified exact path or abstain
For a ranked-evidence request, compare eligible routes' predicted quality and cost
At dispatch, validate source lineage, freshness and current policy
Use a permitted fallback or abstain if the chosen path fails
```

## Research comparison

Replay authorized labeled requests across eligible alternatives to measure costs and quality using the same corpus cut and policy view. For exact results compare the whole output and witnesses with the oracle. For exploratory classes choose task-specific measures such as relevant authorized evidence recall at a cutoff, citation support, judged topical coverage or reference-page accuracy. Report CPU, P50/P95/P99 response latency, cache and index footprint, indexing/update overhead, fallback rates and policy violations. Use results from full matched replays or an explicit evaluation design for alternative routes. A log of only the chosen path leaves other outcomes unobserved. Compare simple rules to fixed BM25, fixed vector and other eligible static selectors as appropriate within each class, and assess behavior under modality, workload and policy shifts. Decide whether additional routing complexity is warranted only after demonstrating a quality/cost advantage. Adaptive-RAG’s retrieval-depth choices motivate the question. They also use a learned classifier that the initial TIDE research does not require. [Adaptive-RAG](https://aclanthology.org/2024.naacl-long.389/)
