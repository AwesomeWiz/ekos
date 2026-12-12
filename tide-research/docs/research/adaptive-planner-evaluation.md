# R2 · Routing mathematics and evaluation

This protocol extends the R1 routing note. It defines the fixture score, what the replay can establish, and experiments to run once scoped adapters are available. [R1 routing objective](adaptive-retrieval-research-notes.md) · [R2 architecture and strategy contracts](adaptive-planner-architecture.md)

R3 adds the 114-case versioned benchmark, held-out sensitivity runs and a measured vector pilot. [R3 benchmark and results](adaptive-retrieval-benchmark.md)

## Objective and units

Let $x$ denote the trusted request and $c$ its certified context. Construct the hard admissible set $S(x,c)$ using authorized source scope, available capabilities, answer contract, time, intent, reasoning, required modalities and the resource budget. Any exact route must meet the full request contract. A ranked route may help with a subset of declared needs if another eligible route can add missing evidence or the result abstains. Cost and relevance cannot compensate for violating an admissibility condition.

For an eligible strategy $a$ use the prototype score

$$
s(amid x,c)=u(a,x,c) - sum_{j=1}^{4}lambda_j widehat r_j(a,x,c).
$$

| Term | Units and measurement |
| --- | --- |
| $u$ | Heuristic utility points in $[0,1000]$, supplied by configuration. Intended to represent answer usefulness, relevant support and coverage for a task class. R2 uses hand-set priors by intent. |
| $widehat r$ | Nonnegative reserved CPU milliseconds, elapsed milliseconds, tokens and number of inference calls. Elapsed reservation is additive for serial replay. Compare it with actual monotonic elapsed time separately. CPU, token and inference reservations are configured budgets, with optional provider-reported actual usage checked against each reservation. |
| $lambda_j$ | Points per CPU ms, wall ms, token or inference call respectively. Specify weights before the held-out run. A zero weight removes a term from ranking while leaving its cap in force. |

For an exact request every eligible strategy is expected to meet the same exactness contract. The score uses only the negative weighted allocation. For other requests sort descending by score and break ties by strategy ID. Each step that runs reserves its complete estimate. Continue only when the strategy has an uncovered target and the remaining resources, step count and actual deadline permit it. Explicit safe fallback after failure leaves its cost charged. This is an interpretable priority heuristic for a serial plan. It does not find a globally optimal bundle of routes.

In the fixture semantic case, vector has utility 770 and reserves 12 CPU ms and 18 elapsed ms. GraphRAG has utility 660 and reserves 24 CPU ms, 30 elapsed ms, 150 tokens and one inference. The replay’s prices are $(1,1,1,20)$. The resulting scores are 740 and 436, so vector runs first if eligible. The 770 points do not mean 77% confidence. BM25, vector or graph relevance scores live in different scales. A future comparison should derive common task utilities from labeled support and answer judgments, estimate uncertainty on separate calibration data, and report sensitivity to prices. A quality-floor variant could minimize expected cost under a conservative measured quality constraint, rather than assigning fixed tradeoff prices across classes.

## Sequential alternatives and complexity

A future information-acquisition policy can use state $(M,D,b,t)$ for unresolved needs, already authorized evidence, remaining resource vector and deadline. It can stop, abstain, or call another eligible strategy. One candidate priority is expected increase in terminal task utility conditional on the current observations, less price-weighted incremental cost. That needs calibrated conditional outcome distributions and an evaluation design that observes or estimates feasible alternative routes. Complementary evidence can break diminishing returns. A graph path may add no terminal utility on its own and add substantial utility once a supporting document is present. Guarantees for adaptive greedy selection require model-specific conditions such as adaptive submodularity. Validate simpler rules first. Consider calibrated or learned routing only if repeated held-out replays establish meaningful and stable gains with the same hard gates, monitoring, drift handling and evaluation costs. [Golovin and Krause, Adaptive Submodularity](https://ocs.aaai.org/Library/JAIR/Vol42/jair42-012.php)

Let $S$ be strategies, $N$ named needs, $B$ attempted steps, $K$ ranked items allowed per invocation, $E\le BK$ retained or inspected ranked items and $W$ complete exact witness reference slots. With fixed keys and bounded provenance per ranked item, enumeration and sorting cost $O(SN+S\log S)$ time and $O(S(1+N))$ space including explanations and candidate targets. Execution overhead is $O(BN + E\log(E+1))$ time with expected constant dictionary operations and $O(E+N)$ extra space for ranked assembly, excluding the plan, adapter work, policy evaluation and provider I/O. Variable lineage lengths add their actual traversal, ordering and validation costs. Exact handoff checks witnesses in $O(W)$ and builds sets of distinct references for the policy port. It retains the original exact answer, whose output size depends on the template. Lower routing overhead cannot bound the underlying join or model workload. [Exact evaluator complexity](../m1-exact-evaluator.md#complexity)

## Reproducible fixture replay

Run from `tide-research` with Python 3.12 or 3.13 and the workspace test environment for pytest:

```text
python -m adaptive_planner.simulation
python -m pytest -q planner-tests
```

The 12 labeled cases cover ownership, issue count, historical ownership, semantic documents, literal identifiers, dependency paths, visual evidence, table lookup, historical graph, cross-document hybrid retrieval, unanswerable requests and denied scope. Fresh exact uses artificial certified data including alternative witness facts. Scripted vector, lexical, graph and GraphRAG results are deterministic tables. No live backend, model, embedding service or database is required. The replay separately records the first route, terminal outcome, safe abstention, multistep and fallback requests, reserved CPU, constraint violations and host planning time. The future TIDE-enabled control reports unavailable. Metadata varies by route availability while the authorization checks and budget rule stay the same.

| Control | Matched outcomes / 12 | Matched first routes / 12 | Labeled abstentions matched / 5 | Reserved CPU ms |
| --- | ---: | ---: | ---: | ---: |
| Fixed vector | 3 | 6 | 2 | 48 |
| Fixed lexical | 3 | 5 | 2 | 24 |
| Fixed GraphRAG fixture | 3 | 5 | 2 | 72 |
| Fixed hybrid fixture, BM25 then vector where eligible | 4 | 5 | 2 | 72 |
| Exact-first with vector for ranked requests | 6 | 9 | 2 | 72 |
| Adaptive deterministic | 12 | 12 | 5 | 140 |
| Future TIDE-enabled | Unavailable | Unavailable | Unavailable | Unavailable |

All six executable controls had zero observed eligibility or reservation violations on this replay. The adaptive route executed two multistep requests, including one fallback after an empty result. The replay’s first-route label is a designed expectation, not an oracle for every acceptable choice. The adaptive row covers more labeled cases because it can choose more scripted capabilities. It also reserves more CPU in aggregate. These are modeled reservations, not observed retrieval costs. Host planning timing is reported as a diagnostic and is too small and environment-dependent to support a production performance claim. The replay gives no empirical retrieval relevance, answer quality, complete search coverage or production GraphRAG comparison.

## Real-data protocol and hypotheses

Separate development and held-out requests by project/corpus and temporal slice. Use written labels for exact binding, time requirements, admissible routes, authorized evidence, modality, conflicting sources and expected abstention. Keep query classes and positive versus missing/denied tests balanced. Use Alen’s independent oracle for exact output. Compare fixed vector, fixed lexical, B1 GraphRAG at the frozen revision, fixed hybrid, exact-first, adaptive deterministic and future TIDE-enabled with matched data cuts, scope, evidence requirements, resource limits and generation settings. Pin model/index versions, record CPU and latency for planning, retrieval, validation/fallback and generation separately, and include ingestion and index costs in a lifecycle view. Evaluate gated fixed routes according to their coverage. Compare efficiency on common answerable cases and also report coverage over the full workload.

Preregister per-class route/eligibility acceptance, evidence recall and citation support, correct abstention/conflict rate, fallback cost, coverage, tokens, calls, CPU, P50/P95/P99 latency and constraint violations. Use exact rows/counts/witnesses for structured evaluation and blinded, source-grounded judgments or reference answers for ranked requests. For empirical comparisons report paired differences over independent trace or project blocks, uncertainty intervals and failure cases. Include unavailable models, late or cancelled adapters, revocation during execution, stale index views and both cheap and expensive fallbacks. Evaluate retrieval routes on the same judged requests where authorized. Logs restricted to a chosen route cannot directly label unchosen outcomes.

| Hypothesis | Comparison and required evidence |
| --- | --- |
| H-R2.1 Cost at comparable utility | Null: adaptive routing has no paired CPU reduction at a predeclared answer/evidence quality floor. Alternative: lower combined planning and retrieval CPU at that floor on held-out heterogeneous, jointly answerable requests relative to the best preregistered fixed eligible control. Report Pareto sensitivity, abstentions and coverage. Uniform workloads or expensive fallback can erase the advantage. |
| H-R2.2 Complementary hybrid evidence | Null: conditional second retrieval produces no increase in correctly supported multi-part answers at a fixed budget. Alternative: higher independently judged support than fixed single-route controls on mixed-modality or cross-document requests. Compare with always-hybrid for cost and conflicts. Missing provenance or incompatible evidence should trigger abstention. |
| H-R2.3 Validated reuse contribution | Future null: enabling A3 leaves equal or higher total CPU than exact-first on repeated exact requests. Alternative: lower CPU with zero oracle disagreement and zero unauthorized release under identical scopes. Count failed validation plus fresh fallback. High policy churn can reverse the result. This experiment awaits approved A3 and a real supported testbed. |

Exact-equivalence, eligibility and authorization gates are mandatory properties, independent of statistical hypotheses. One unexpected exact or policy failure invalidates the corresponding efficiency comparison. No production hypothesis is accepted based on the synthetic replay.

The next independently executable milestone is to expand the fixture suite into a versioned benchmark with independent route and evidence labels, held-out replay sets and explicit calibration/ablation for the fixed score. Keep it isolated from production and compare outcomes against the frozen fixture baseline before integrating new capabilities.
