# FR1 · Controlled enterprise knowledge execution comparison

26 December 2026 · [Frozen protocol](protocol.md) · [23 figures](results/charts.html) · [CSV tables](results/tables.csv) · [Statistics](results/stats.json) · [References and data rights](references.md) · [Reproduction and review](review.md) · [File inventory](manifest.sha256)

**Decision. Proceed to independent evaluation. Hold production and general comparative claims.** The strongest result is the size of the error from ignoring observation time even when effective time is respected. The most important counterexamples are the cost of cold indexing, dense updates, the external lexical win, and zero verified transfer diagram answers.

## Audit and design

Baseline `b588b68b3618c3c247ad9506e3a5b631cc409411` descends from `0244412799e7ae0f036c8c2f4057f90ce82ec5f8`. No product code was changed. The remote productization SHA was reconfirmed. Remote heads inspected included Arnold's temporal integration at d23e97a98b4dda9fb4b55f9a4efa1b42e4b07de2, geometry at 4a45e1624f8b9f467373298aa8a5179b4220b4b2, document extraction at b53dda861addd69ba95ba8a9bae6f2188396bb72 and Antony's Phase 2 at c9b6117af5ead71fd25396830b5bacd7dc4cea60. These are coordination references, not additional integrated parents. The TIDE technical specification in docs/phase 2 is a proposal. The operative checks are tide/templates.py, tide/evaluator.py, tide/dependencies.py, tests/at01_harness.py and the separate tide-oracle/oracle_main.py. The original [V3 design](../../docs/research/unified-knowledge-execution-architecture-v3.md), [contracts](../../docs/research/knowledge-execution-contracts.md), [Task 1](../../docs/research/v3-research-evaluation.md), [Task 2](../../docs/research/v3-task2-qualification.md), [Task 3](../../docs/research/v3-task3-qualification.md), [technical handover](../../docs/research/v3-final-integration-handover.md) and [application handover](../../../docs/productization-handover.md) delimit the implementation.

| Prior work | Evidence class and reuse |
|---|---|
| R1 A4 design, R2 adaptive_planner and R3 benchmarks/adaptive | Design, controlled planning and retrieval measurements. The prior [BGE/Chroma experiment](../../docs/research/adaptive-retrieval-benchmark.md) involved 17 documents and 12 judgments. This run uses BGE vector scoring outside Chroma. No A4 activation. |
| R4 model_runtime and R5 multimodal_reasoning | Earlier real model pilots and fixture support tests. FR1 separately measures local generation and reruns the scripted support workload. |
| R6 agent_runtime, R7 enterprise_workflows and R8 intelligence | Bounded controlled workflows and integration gates. Reused typed compiler and workflow operator tests. No autonomous external action. |
| V2, V3, Tasks 1–3 | Previously observed controlled QA, maintenance microbenchmarks, measured physical extraction and simulated placement. The previous comparator IDs do not carry over. In particular the old Task 3 retrieval cuts reused cached reads, while FR1 actually supplies the cut to the operator. |
| Oracle, AT01, earlier 891 research and 3,241 Oracle tests | Independent evaluator implementation and engineering controls. Previous test counts provide no QA denominator. No independent reviewer has adjudicated FR1. |

The package validates 30 Task 2 and 134 non-self Task 3 entries. One and nine paths respectively changed in subsequent published work. All matched their historical pins. Both conversational manifests, all four Oracle fixture digests and the 71-file productization manifest match. See [environment](results/environment.json). Strict targeted regression passed 74 tests including five fresh AT01 lanes, 470 comparisons over 94 checkpoints. Five additional FR1 tests and the separate authenticated route test passed. This was a focused regression. No guarded credit.

## WP2–5 · Matched retrieval and source boundaries

Every V3 adapter sees the same prefiltered records with the same text, aliases, metadata and links. B1–B5 take three candidates and call the same deterministic operator. B6 and P1 retain complete eligible access and differ in eagerness. Scores require exact expected status, exact citation set and inclusion of every expected string. Negative cases require the right status. A correct answer may still contain surplus text. This rubric cannot establish semantic truth of all generated claims. Candidate precision, recall and reciprocal rank use the 50 positive cases only. Typed traces represent consumed evidence, not a conventional ranked list.

| Mode | All /150 | Correct positive /50 | Wrong cited | Missed positive | Correct negative /100 | Candidate recall | Precision | MRR |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| B1 BM25 |120|30|0|20|90|.600|.367|.600|
| B2 BGE |114|24|6|22|90|.613|.353|.580|
| B3 BM25 then graph neighbors |115|30|5|20|85|.600|.367|.600|
| B4 rank fusion |118|28|4|18|90|.630|.380|.610|
| B5 heuristic |121|31|4|15|90|.660|.407|.677|
| B6 eager typed |150|50|0|0|100|1|.283|.808|
| P1 progressive typed |150|50|0|0|100|1|1|1|
| ABL-CONT no history |140|40|0|10|100|.800|.800|.800|

[Raw comparison](results/comparison.json). The B5 minus P1 paired accuracy gap was −19.3 percentage points, descriptive scene bootstrap interval −24.0 to −14.7. B6 tied P1. Restricted visibility of the top three can hide conflicts, duplicates and dependencies. These diagnostic cuts cannot authorize absence or be served as certified answers. B3 and B5 are local analogues. Full GraphRAG, LazyGraphRAG and learned Adaptive-RAG remain open comparisons.

[External pilot](results/external.json). On 192 unchanged TAT-QA development questions with 32 candidate parent contexts, BM25 hit@3 was 183/192 (MRR .872), BGE 171 (.808), fusion 180 (.878). Lexical retrieval won hit@3. Fusion had slightly higher MRR. Neither metric is table QA. The exact [dataset and licensing notes](references.md) explain sampling and truncation.

[Public review cards](results/public-cards.json) derive 35 questions from previous public receipt examples covering commit timestamps, pull request or issue state and Jira status. The separate read-only local receipts summarize 10,000 commits across ten repositories after replacing a missing Click receipt with its successful retry, 5,000 Jira issues, two additional Confluence space receipts and eleven document entries. They are outside this branch. No current certified enterprise snapshot, publication grant, Slack handover or linked cross-source release was established. These are unscored observed records. No private data was imported. Contributor, description, dependency, architecture, numerical, historical, ambiguous and unavailable cases remain separate controlled fixtures in V3, workflows, AT01, PDF and application probes.

## WP6 · Time and correctness

[Raw time matrix](results/temporal.json). Three replays per case. One vote per distinct checkpoint. Complete comparison includes status, answers, evidence and witnesses. Harness checks context for the four proper lanes. Deliberately wrong clocks are scored on result only. A lucky match does not certify the requested point.

| Mode | Current /78 | Historical /15 | Future /1 | Overall /94 | Wrong exact outputs | Median ms |
|---|---:|---:|---:|---:|---:|---:|
| Fixed known epoch 1 |39|6|0|45|49|2.09|
| Latest known, requested valid date |78|3|0|81|13|2.22|
| Latest known, fixed Dec 26 date |64|0|0|64|30|2.20|
| B7 fresh synthetic |78|15|1|94|0|2.13|
| SQLite + fixture policy |78|15|1|94|0|99.55|
| Synthetic + pinned authority |78|15|1|94|0|2.77|
| SQLite + pinned authority |78|15|1|94|0|98.32|

The 94 outcomes include 74 exact, 16 insufficient-data and four unavailable. Current/history refer to observation epoch relative to committed head. The wrong-exact rate is a stale-output proxy including witness and future-epoch errors. SQLite timings include fresh ledger setup, event application, read, checks and disposal. They are not steady-state query latency. The complete [ownership retrieval supplement](results/ownership.json) isolates clock filtering with BM25 and identical owner-set extraction on eleven cases. Static, refreshed, observed-only and both clocks matched 6, 5, 8 and 11 respectively. This lighter target omits witness equality.

[Durable path](results/durable.json) exercised all four templates, four timeline deliveries including empty results, and four withheld controls including revocation. [A2](results/a2.json) measured three runs at each of 10 and 100 issues. At 100, median initial ingest was 1,282 ms, deletion 4.13 ms and fresh reevaluation 23.93 ms. No claim about live propagation. Coverage wildcard ambiguity across source instances remains a blocker. Preserve four provisional C-09 guards, P-14/P-17, A1-M0 review, C-17 and admission gates.

## WP7 · Costs, recovery and negative regimes

[Maintenance](results/calibration.json) used eight topologies varying depth, shared dependency and alternative proofs. Three trials each. Timed refresh includes change detection, policy checks and state updates. Development widths and test widths were disjoint, with the same graph families. All compared live findings matched full recomputation.

| Refresh total ms | Full | Selective | Current heuristic | Development-fit width threshold |
|---|---:|---:|---:|---:|
| Sparse, 1 or 4 of 128 |72.03|60.58|76.11|58.64|
| Dense, 64 or 120 |78.32|97.66|103.55|80.65|
| All 120 including width 16 |185.76|188.63|219.80|171.04|

Fit uses the event width supplied by the workload, a privileged input if the real producer cannot supply it cheaply. Development full and selective timings alone cost 321.24 ms. This exceeds the 14.72 ms evaluation saving vs full. Median initialization per turn was 1.47 ms. The [original event mix replay](results/events.json) again favored selective over heuristic, 309.55 vs 346.22 ms, full 351.42 ms. Zero missed changed findings and 4,176 rechecks with unchanged output. A recheck can be necessary even when a result is unchanged.

| Entities | Capture ms | Build ms | Scan ms | Warm lookup ms | Estimated reuse crossover | Update 1 / 10 / 25% ms | Recovery ms |
|---:|---:|---:|---:|---:|---:|---|---:|
|1,000|56.64|130.78|14.21|.0723|14|4.71 / 6.99 / 68.87|138.59|
|10,000|757.65|1,608|145.74|.0715|17|43.83 / 41.92 / 653.28|1,489|
|100,000|7,382|16,070|1,231|.0738|20|457 / 476 / 6,588|15,616|

[100k raw](results/scale100000.json). Three trials. Crossover is ceiling of capture plus build divided by scan minus warm cost for a unique alias. At 100k, ten reads favor scan, 100 favor reuse by this estimate. This excludes updates. Publication replacement and eligibility removal are measured separately. Resolution matched scan for unique, ambiguous and absent targets. Four threads also exercised 100 reads per trial. No parallel speedup claim. At the larger scale checks only 882 MiB were available. The single-partition cap is 100k. Neither 500k nor one million ran.

[Serving replay](results/serving.json) includes compilation and answer composition. At 10k, median scan, rebuild, reuse and single correction were 107.70, 1,211.34, 1.08 and 34.33 ms. Excludes upstream item capture. At 1k separate traced Python peak was 5,610,972 bytes. No process RSS or accelerator energy estimate. The older 0.066 ms warm lookup was a microbenchmark.

## WP8–10 · Language, model calls and security

[V2](results/v2.json) adaptive matched 180/180. Removing continuity or limiting clauses each matched 165, lexical slicing 76. [Targeted perturbations](results/robust.json) use fifteen previously seen names across sixteen variants. Literal matched 105/240, normalized 225/240. Both passed all clean prompts. Normalization yielded 180/195 positives and 45/45 expected non-releases. All 15 prefix misses were clarifications. Prefix targets also have overlapping names, so a clarification can be safer than the assigned positive label. No wrong-source binding was observed on this probe. This is a wording ablation, not a pure edit-distance effect. The route field indicates actual intent routing without a separately annotated intent gold set. A [supplementary component-only ablation](results/wording-stats.json) kept synonym rewriting. Without fuzzy component correction, 90/195 positives bound correctly and 135/240 cases passed overall. With correction, 180/195 bound and 225/240 passed. Zero incorrect resolved locators were observed. The metadata route was reached for 195 vs 180 positive queries because 15 ambiguous prefixes were intercepted. Every scene shared the same template perturbations, yielding a degenerate bootstrap interval. This is no estimate of variation across natural user questions.

[Model probe](results/generation.json). Twenty synthetic prompts, fifteen positive and five negative. One independent local request per prompt per generation configuration. The first JSON arm had 16 rejected shape or citation outputs and one inconsistent response. Retained as failures. Subsequent schema, dense and full-context arms are exploratory. No model tuning. Each generated arm used the same model and 96-token ceiling.

| Mode | Correct positives /15 | Correct negatives /5 | Failed contract | Calls | Input / output tokens | Median ms |
|---|---:|---:|---:|---:|---|---:|
| BM25 Qwen JSON |0|0|17|20|3696 / 311|613|
| BM25 constrained |5|0|1|20|3696 / 279|497|
| BGE constrained |5|0|1|20|3865 / 347|592|
| Full eligible constrained |7|0|0|20|6244 / 334|946|
| Typed BM25 cut |5|5|0|0|0 / 0|.65|
| Typed BGE cut |9|5|0|0|0 / 0|.76|
| P1 full |15|5|0|0|0 / 0|1.60|

Model outputs are offline proposals. Untyped answers with citations can still be wrong. Zero generated tokens on typed runs excludes BGE encoding. The full-context difference reflects a small schema-specific test and a weak model prompt. No representative long-form explanations were tested. BGE ranks were cached. Its V3 and robustness batch took 52.66 s for 416 distinct inputs after 1.71 s model construction. TAT-QA embedding batches took 68.44 s documents and 21.89 s queries. Typed cut times exclude ranking. Qwen times include the loopback request and decoding with recorded runtime durations, first-load costs and cache effects. No first-token timing. Trials spanned two sessions and model residency varied. [Authenticated application](results/application.json) TestClient median/p95/p99 were 35.56/69.32/123.23 ms on 120 calls. All six prompts passed 20 rotations each. This excludes startup, login, browser and network. The six fixed vs bounded workflow pairs passed identical expected checks, averaging 1.7 vs 3.7 ms.

[Evidence](results/evidence.json) full mode matched 30/30, 11/11 expected values and 15/15 support pairs. It released no unsupported claims. The separate matched-slot heuristic proposed 17 unsupported drafts. These are different algorithms, not a clean causal removal of the verifier. Every fusion mode retained release verification. None released unsupported claims. [Authority checks](results/denial.json) rejected 13 foreign, changed or incomplete bindings. [Hidden pairs](results/pairs.json) had zero sentinel disclosures or output changes across 150 pairs. The harness removed hidden inputs before ranking, so this measures downstream invariance under that assumption. Additional fixtures cover cell revocation, replacement, partial paths, withdrawn evidence, expiry, cancellation and stale tokens. This cannot certify live providers, timing noninterference, atomic production revocation or transitive authorization across services.

## WP11–15 · Transfer, placement and acceptance

[Physical evidence](results/documents.json) found the expected heading and nine cells. Eight numerical operations with checked cell paths and nine composite positive or withheld cases passed. A string-presence diagnostic found three of eight displayed values, with possible accidental matches. It is not an equivalent numerical reader. Fourteen generated shape probes and four development probes passed their expected decisions. The separate transfer set retained **zero verified structural answers across 14 pages**, ten uncertain and four incomplete mappings. Earlier [candidate annotations](../task3/candidates.json) had 14/15 node precision, 14/14 recall and eight of eight directed candidates on three post-inspection pages. No structural credit follows. No AI image understanding, OCR or upload calculator admission.

[Simulation](results/simulation.json) only. Static and round robin accepted 107 and 114 of 120 simulated jobs, load and cost accepted 120. Cost simulated mean latency 233.25 ms vs static 859.72 ms on different accepted subsets. No live speedup. See [review gates](review.md).

Hypotheses H1 and H5 have narrow workload support, H2 passed within frozen scope, H3 holds only in sparse regimes and H4 depends on reuse. H6 has suggestive draft evidence only, H7 met the finite observed target. H8 lacks a matched strong document baseline and transfer coverage. H9 is untested live. No claim of general RAG superiority, research novelty, production safety or independent acceptance is warranted.
