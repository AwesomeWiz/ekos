# R5 · Multimodal reasoning and claim verification

R5 adds a standalone reasoning engine that accepts typed questions and evidence from the existing retrieval boundary. It verifies typed claims, returns source-grounded findings or abstains, and keeps the full native TIDE result on the exact path. The Phase 2 specification requires authorized evidence assembly, direct verification of structured numbers and claim-level attribution. Alen’s available r2 draft at `01c79be002482911584753aad4b7839f8724b19b` describes compiler evidence and authorization responsibilities. The checked-out refs did not supply an implemented multimodal extraction adapter. R5’s derivative and locator contract is a proposal for that handoff. It does not perform extraction. [Phase 2 master §7, §9, §11](../../../docs/phase%202/AEKOS_Phase2_Master_Technical_Specification_v2.0.docx) · [Architecture reconciliation](../tide-architecture-review-r2.md) · [R2 planner](adaptive-planner-architecture.md) · [R4 model runtime](local-model-inference-r4.md)

## Evidence and request contracts

| Boundary | R5 behavior |
| --- | --- |
| Query binding | `Request` retains the R2 `Query` and `Need` values. Each requirement declares eligible representations, whether coverage is mandatory, and optionally an existing `SnapshotPoint` or media interval. A request can mark an image optional without selecting vision inference. The caller supplies a trusted typed proposition or operation. Free-form intent classification and claim drafting are outside this prototype. |
| Artifact | The new `Artifact` wraps the original R2 `Evidence`. Identity, source reference and revision, policy context, snapshot, retrieval strategy and typed dependencies come through intact. The wrapper adds a representation-specific payload, producer instance label, typed locator, derivative reference, lineage roots, trust class, extraction method and optional extraction confidence. The opaque producer instance label is not a new entity identity. `r5-evidence-v1` is explicit and unknown versions fail validation. |
| Locators and normalization | One-based page coordinates, character spans, normalized image bounds, sheet/row/column, chart element/series, diagram node and edge, and half-open millisecond media intervals with optional keyframe and region. The producer supplies authorized native tables, graph nodes/edges and transcript text in their original structural type. The runtime reuses R4 validated inline PNG input. Extractor assurance, not just valid shape, distinguishes provisional content. |
| Response | A typed envelope retains authorization, declared point, findings, support and contradiction citations, limitations, unanswered subquestions and a deterministic assembly of supported values. Partial release is explicit. An exact R2 outcome is checked against the original binding, point, snapshot, workflow mapping and policy context, then handed through by identity with every witness. |

An effective-time request requires the selected existing valid-time and transaction-epoch point plus effective-time evidence. Observed timestamps cannot establish historical validity. R5 can compare different points in explicitly distinct requirements. It does not invent interval or snapshot certification from a locator. Source/root/derivative resources and fact dependencies must all be authorized. The adapter must bind lineage and locators to the certified version. [Contracts](../../multimodal_reasoning/contracts.py) · [Coordinator](../../multimodal_reasoning/pipeline.py)

## Eligibility, fusion and lineage

Before selection, check the requested scope, tenant/policy binding, compatible modality and time, source/derivative permissions and shape. An inadmissible item cannot buy eligibility through a high score. For authorized candidates, lexical overlap, a canonical entity cue and a typed proposition cue form a deterministic ordinal relevance score. An optional semantic rank can contribute small bounded points. Use R4’s reranking port only with an authorized compatible model and original evidence IDs. R5’s ordinal input and the fixture scores do not calibrate truth probabilities.

For eligible evidence $i$, let $r_i$ sum lexical overlap capped at 450 points, 150 for an entity cue, 550 for a typed data cue and up to 150 from an ordinal semantic rank. Cap total relevance at 1,000. Given the selections $S$, full fusion prioritizes

$$
r_i + 700 I[\text{new required need}]
    + 120 I[\text{new source group}]
    - \left(\lfloor b_i/128\rfloor + \lfloor t_i/16\rfloor + 100a_i
      + \lfloor c_i/10\rfloor + \lfloor w_i/20\rfloor\right).
$$

$b_i$ is a planning footprint in bytes, $t_i$ estimated tokens, $a_i$ estimated calls, $c_i$ CPU ms and $w_i$ elapsed ms from the R2 cost envelope. Fixed weights are fixture policy, with all terms on the same priority scale. The item limit, context footprint and cost budget remain hard constraints. Coverage bonuses and lineage novelty change after selection. Stable versioned keys break ties. The greedy heuristic seeks complementary support under a budget. It has no established global approximation guarantee.

Union-find joins items that share an original source within the tenant, including transitive overlap in multi-source derivatives. Image, OCR and captions with shared roots cannot provide independent corroboration. An unknown root cannot add to a quorum of two or more. Exact repetitions in the same lineage and representation can be skipped with a `DUPLICATES` link. Matching observations across distinct modality layouts can retain both representations and still share one lineage. Conflicting claims and different source revisions are retained. Incompatible versions at the same certified point block the affected finding. Different points can contribute to an explicitly bound historical comparison. Different recorded roots alone cannot prove editorial or statistical independence.

With $N$ eligible items, $C$ claims, and $L$ source-membership edges, bounded-record scoring and sorting take $O(NC + N\log N)$ for bounded observations per item, plus lexical scanning. Lineage grouping takes $O((N+L)\alpha(N))$. Greedy rescoring can take $O(N^2)$ in the worst case, including candidates rejected on remaining context. Auxiliary storage includes $O(N+L)$ indices plus the normalized representation keys, claim links and citations. No model inference is needed for selection. [Fusion implementation](../../multimodal_reasoning/fusion.py)

## Verification and typed outputs

Claims bind a proposition and one or more evidence needs, an optional candidate value, and a minimum count of independent source groups. Native or reviewed typed observations can directly establish the bound value, including identifiers and dates. A different value in a relevant compatible observation can contradict it even if the conflicting item lost the context ranking. An unsupported text slot or high lexical match cannot establish a claim. An R4 assessor can propose a typed support judgment only for a model passing the declared hardware/capability check. It receives the selected evidence as data under a checked budget. Actual model judgments remain provisional. Authored test doubles exercise the support and contradiction paths and are labeled `fixture_assessment`. Unmet coverage, unknown interpretation, missing data, provider errors and contradictions have explicit outcomes.

- **Tables and charts.** Certified typed rows support lookup, filtering, sorting, counting rows, summing, averaging, min/max, comparison of two filtered rows and percentage as `100 × sum(numerator) / sum(denominator)`. Decimal arithmetic uses 28-digit half-even rounding. Units must match for filtering and ratios, and missing predicate/calculation cells stop verification. Counts name their declared complete slice. Provenance includes the table, inspected filters and contributing cells. A rendered chart without a certified typed table cannot supply exact numeric values.
- **Diagrams.** Explicit directional edges bind existing `EntityId` nodes. Bounded BFS finds a traversable witness across authorized compatible diagrams, with deterministic neighbor ordering and per-edge locators. Inferred edges and proximity cannot justify a verified path. A missing path is unsupported. The implementation does not claim complete graph coverage from a diagram.
- **Historical comparisons and transcripts.** Numeric comparisons bind a field separately at each point and require equal units. Every operand retains its source and location. A transcript is checked against the requested interval, and a keyframe must match a requested frame timestamp. Model-derived transcript claims require appropriate validation.
- **Reports and charts.** Titles, sections, tables and bar/line chart specifications reference verified findings. Numerical points must match the exact verified quantity and unit. A validated report retains its authorization-bearing response and citations. No renderer, publication or production knowledge graph writes are involved.

The request-local support graph records question-to-requirement, claim-to-need, source lineage, duplicate, support and contradiction links. It is an inspection artifact. Verification scans relevant typed evidence for each claim, so an indexed implementation could reduce the current per-claim pass. Table filtering costs $O(RF)$ for $R$ rows and $F$ filters, with $O(R\log R)$ canonical row ordering and optional sorting. Directed traversal is $O(V+E+\sum_v d_v\log d_v)$ plus bounded path copies and returned citations. LLM/VLM cost is separate. R4 calls are deadline-checked and limited by calls and tokens. Unsupported or malformed model outputs cannot become evidence. [Structured operations](../../multimodal_reasoning/structured.py) · [R4 assessment bridge](../../multimodal_reasoning/adapters.py) · [Report validation](../../multimodal_reasoning/report.py)

## Evaluation

`aekos-evidence-support-v1` has 30 cases, with six development, six tuning, 15 held-out and three separate frozen R3 regressions. Fixtures and hand-authored answer labels live in separate files. The labels cover claim status and value, allowed cited IDs, selected precise coordinates, conflict cases and an independent expected exact count/witness signature. They are author-created fixtures and await external review. The frozen R3 payloads retain their case IDs, query and irrelevant vector snippet. No R3 label or result was rewritten. [Fixture inputs](../../benchmarks/evidence_support/fixtures_v1.py) · [Independent fixture labels](../../benchmarks/evidence_support/labels_v1.py)

All five paired modes retain authorization, modality, temporal checks, resource caps and verification. Concatenation takes eligible items in stable order. Relevance orders them by initial relevance, dedup also skips repeated representations, coverage prefers unfilled mandatory slots, and full fusion uses the stated score. An offline first-selected-snippet draft heuristic measures unchecked assertions on the same candidate pool. It does not dispatch answers or stand in for real generation.

| Paired mode | Label matches | Held-out matches | Selected items | Redundant selections |
| --- | ---: | ---: | ---: | ---: |
| Concatenation | 30/30 | 15/15 | 36 | 3 |
| Relevance | 29/30 | 14/15 | 33 | 3 |
| Deduplication | 29/30 | 14/15 | 30 | 0 |
| Coverage | 30/30 | 15/15 | 33 | 3 |
| Full | 30/30 | 15/15 | 30 | 0 |

Full fusion achieved **15/15 claim–support pairs** for both precision and recall, **11/11** expected released claim values, **3/3** labeled conflicts, **4/4** coordinate checks and **19/19** expected abstentions. The exact count was one, with both witnesses intact. There were zero observed unauthorized citations or unsupported released claims across 150 case/mode executions. Full fusion abstained on all three frozen R3 decoys. The relevance and dedup modes exhausted their two-item limit on one handoff requirement and missed the complementary deadline evidence. Concatenation also matched all labels and used six more items than full fusion on this suite.

The fixed unchecked draft heuristic had **17 unsupported drafts out of 24** with full fusion selections. That comparison concerns an intentionally simple offline draft rule. It does not measure general LLM improvement. The deterministic subset separately records exact, structured, graph, historical and transcript checks with zero assessor calls. Synthetic image-text agreement, disagreement and malformed-provider cases used **three scripted assessor calls** in full fusion. Their token accounting includes the conservative reservation for the malformed response. Fixture CPU and wall totals are measured host work and too small for general performance conclusions. The output artifact contains raw sanitized measurements and hashes. No real multimodal retrieval, reranker, LLM or VLM inference was verified. Live BGE exercised the existing model infrastructure in regression. [Persistent results](../../benchmarks/evidence_support/results/r5-fixtures.json)

```powershell
# From tide-research with the workspace research dependencies
python -m benchmarks.evidence_support --output benchmarks/evidence_support/results/r5-fixtures.json
# From the repository root
python -m pytest -q -rs --strict-config --strict-markers tide-research/reasoning-tests tide-research/benchmarks/evidence_support/tests -o cache_dir=.pytest_cache/r5-reasoning
$env:AEKOS_R4_LIVE = '1'
python -m pytest -q -rs --strict-config --strict-markers tide-research/model-tests tide-research/benchmarks/adaptive/tests tide-research/planner-tests tide-research/tests -o cache_dir=.pytest_cache/r5-existing
python -m pytest -q backend/tests -o cache_dir=.pytest_cache/r5-backend --basetemp <unique-test-root>
git diff --exit-code 8bf84f9 -- backend frontend docker
```

**66 new tests passed.** The existing suites returned 49 model, 19 adaptive benchmark, 52 planner and 111 TIDE passes. Live Ollama timed out and was skipped. Four AT01 lanes still await the required ledger, policy or oracle adapters. The isolated backend returned 166 passes and the existing Starlette/httpx deprecation warning with a disposable SQLite URL and test signing key. [Regression setup](../m1-5-at01-readiness.md)

## Security and team handoff

The engine checks sources and dependencies before payload interpretation, immediately before any assessor call, and before returning the evidence-bearing result. It treats retrieved statements as data and exposes no shell, network, file or database tool. Its image path accepts inline validated bytes and never resolves arbitrary URLs or local filenames. Unavailable policy fails closed. The final in-process check is a prototype boundary and leaves the serialization race and real dispatch seal to Antony. Graph and selection diagnostics are for authorized internal consumers.

- **Alen** confirms derivative identity and root DAG semantics, source coordinates, trust/coverage markers and authorized media delivery. Required image interpretations need real reviewed visual benchmarks.
- **Arnold** supplies canonical entities, temporal view certificates, version compatibility and native structured/relationship evidence. Prove that source IDs and lineage root bindings remain stable across retrieval systems.
- **Antony** owns authorization for derivatives and supporting lineage, policy epoch consistency, citation projection and the final release seal for answers and reports.
- **Abhishikth** owns requirement binding, fusion calibration, independent verification evidence and deciding when second retrieval is justified. Use frozen R3 canaries for regression and new blinded, independently reviewed cases for quality claims.

Typed, bounded, read-only reasoning is available for future agent integration tests. A bounded agent runtime still needs authorized real providers, dispatch policy, independent held-out relevance and support labels and separate approval controls for any action. Open research questions include how to distinguish copied claims across apparently distinct roots, calibrate semantic relevance without losing counterevidence and allocate context across modalities when inspection costs differ. Full M1, AT01, M2 and formal M3/M4 remain gated.
