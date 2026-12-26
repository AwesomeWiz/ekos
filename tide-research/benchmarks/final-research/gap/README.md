# AEKOS FR1 · comparative research supplement G1

26 December 2026 · [Paper tables and five charts](results/paper.html) · [147 table rows](results/paper.csv) · [All matched cells](results/matched.csv) · [Baselines](official.md) · [Independent evaluation](review.md) · [Inventory](manifest.sha256)

**Proceed to an independent 96-case pilot. Hold general architecture, independent validation, novelty, production and live enterprise claims.** This supplement separates how much evidence a reader can see from how it interprets that evidence. The earlier top-three deficit depends strongly on acquisition. A reader difference persists under matched evidence. There is no observed correctness gain from progressive over eager execution.

## Design and outcomes

[Design](design.md), [raw observations](results/matched.json) and [scoring code](judge.py). Six rankers × six candidate caps × three context limits × three readers yield 324 paired cells on the same 150 previously observed questions. There were 1,946 unique ordered cuts within cases. Reader order rotated across three timings per cut. Each paired comparison has the same eligible source records, previous question, rank order and byte cap. Empty, five-, six- and seven-record views make k=10 and k=20 repeats of full access. The original ordering is a control susceptible to record layout bias.

The positive group contains 40 answer and ten extraction cases. The other 100 include 65 missing, 20 clarification, ten temporal and five conflict cases. Require exact status and citation set and literal value coverage. Values can accidentally match substrings. Count every required source equally within its question for candidate recall. Citation totals compare predicted IDs with required IDs pooled across cases. These are reference matches, without a claim-level entailment guarantee.

| Rank, unlimited context | Progressive k=1 | 3 | 5 | 10 | 20 | Full | k=3 candidate recall | k=3 cited matches / emitted | k=3 clarify /20 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| BM25 |95|120|150|150|150|150|.600|55/55|15|
| BGE |90|114|149|150|150|150|.613|41/43|15|
| BM25 + dependency walk |95|115|140|150|150|150|.600|55/65|10|
| Reciprocal rank fusion |92|118|148|150|150|150|.630|54/54|15|
| Description switch |95|121|149|150|150|150|.660|61/61|15|
| Input order |105|125|135|150|150|150|.800|65/85|10|

**Evidence effect.** BM25 progressive went from 120 to 150 by increasing k from 3 to 5. At full k, a 512-byte cap yielded 114 correct with ten correct clarifications and five erroneous commitments. A 1,024-byte cap yielded 150 even though only 135 cases had all eligible records. Pack whole sorted-key JSON records until the first overflow, counting UTF-8 and newline separators. This caps serialized evidence, excluding the query and prior. The BGE encoder also has its own token cap. At k=5, the dependency walk achieved perfect positive candidate recall yet made five wrong commitments on ambiguous cases. A high score on a partial view cannot certify completeness or justify an absence claim.

**Reader effect.** BM25 V2 vs progressive yielded 80 vs 95, 85 vs 120, 105 vs 150 at k=1,3,5. At full acquisition each ordering yielded 105 vs 150. V2 already supports structured metadata. This contrast includes differences in supported operators, entity binding and refusal semantics. It cannot identify a pure typing effect. Eager and progressive produced identical status, answer and citations across every distinct cut. They share an implementation and rubric.

**Cost.** Summed per-stage median wall times for serialization, ranking, packing and execution over 150 BM25 full cases were 44.33 ms V2, 201.72 ms eager and 193.48 ms progressive. The faster V2 reader missed 45 outcomes. Input-order progressive took 175.28 ms at full access. BGE full progressive cost an estimated 35,849 ms including model setup, encoding 105 unique texts and 114 unique queries. The switch charges shared build plus its fraction of distinct query batch time. See build_ms, query_batch_ms, cached_total_ms, cached_cpu_ms and estimated_total_ms. Batch reuse, CPU timer granularity, short operations and shared warm state limit timing interpretation. These are component sums excluding web, provider, authorization and release overhead. No sustained latency advantage is established.

## Model and external findings

[Local calls](results/qwen.json) · [Matched decisions](results/model-audit.json) · [Model pin](../results/ollama.json). Only Qwen3:1.7b on Ollama 0.40.25 and cached BGE-base-en-v1.5 were available for their respective roles. No approved stronger generator was available. Added 40 local calls at BM25 k=1 and 5 with the unchanged schema prompt, 2,048 context, 96-token output ceiling, temperature 0, seed 1729, thinking disabled. Reused FR1 k=3, full, BGE-3 and legacy observations. Verified candidate IDs and order. Each arm uses 20 cases. The deterministic reader can return specific negative statuses while generation is scored on values, citations and empty abstention. Their available evidence matches, their output languages differ.

| Arm | Pass | Invalid contract | Missing evidence primary | Citation | Value | Any evidence miss | Progressive pass | Median client ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| BM25 1 |5|13|0|2|0|10|10|337.40|
| BM25 3 |5|1|9|5|0|10|10|496.91|
| BM25 5 |7|0|0|11|2|0|20|834.15|
| BM25 full |7|0|0|11|2|0|20|945.73|
| BGE 3 |5|1|5|5|4|6|14|591.76|

Primary errors are assigned left to right. Invalid includes inconsistent answer/citation presence, even with syntactically valid JSON. Any evidence miss overlaps other columns. The older unconstrained JSON arm passed zero. Sixteen recorded ValueErrors lack the raw detail to disambiguate contract failures, one additional failure was malformed and three had citation errors. A wrong value with correct references shows a residual answer error. The internal reasoning process was unobserved. No prompt fitting or model escalation.

**TAT-QA.** [Predictions](results/tat-predictions.json) and [official metric outputs](results/tat-scores.json). On the same 32 public development contexts, FR1 parent hit@3 was 183/192 BM25, 171 BGE and 180 fusion. G1 supplied the correct table and verbatim question for all 98 table-only questions. The model received no answers or derivations. It used 4,096 context and 96 generated tokens with scale and array output. The authors' metric scored original gold objects. Arithmetic 0/60, count 0/2, span 0/24, multi-span 3/12. Overall EM 3/98 (3.06%), mean F1 .09367. One length-limited output stayed in the denominator. The other 47 text and 47 mixed questions are outside this pilot. This measures a local model on an adapted input with original labels. The authenticated V3 physical calculator has no qualified adapter for arbitrary public tables. No V3 numerical benchmark credit.

**Other public subsets.** [Observations](results/public.json) and [input pins](datasets.json). BM25 recovered every supporting title at k=1/3/5/10 for 0/14/17/30 of 30 untruncated HotpotQA distractor validation rows respectively. The last cap exhausts all contexts. This convenience sample measures title retrieval only. TimeQuestions metadata audit sampled 100 of 3,236 development items with seed 1729. Tags overlap (42 explicit, 33 temporal answer, 22 ordinal, four implicit). No pinned compatible temporal fact graph or transaction-time history was supplied. No QA or bitemporal score. See [published baseline investigation and commands](official.md) for three unexecuted implementations. No analogue receives official credit.

## Calibration and lifecycle

[FR1 development and evaluation](../results/calibration.json) · [72 sequences](results/cycles.json) · [576 cost projections](results/amortization.csv). FR1 development refresh cost 321.2394 ms. Evaluation saved 185.7569 − 171.0389 = 14.718 ms against fixed full. One fit pays back after 22 identical evaluation cycles if the saving persists. At 21 cycles it still costs 12.1614 ms more. This calculation excludes collecting new labels and future drift.

G1 uses 128 leaves, depth three, alternative proofs, with or without extra shared dependence on leaf 0. Each event flips the first w leaves. Sparse alternates 1/4, dense 64/120, mixed repeats 1/4/16/64/120/4, shift changes from sparse to dense halfway. At 1/10/100 materialized dictionary reads per update and three shuffled trials per setting, all four strategies agreed on outputs across 1,728 updates and on reconstructed state. These reads do not run full user queries. The original policy receives arrivals, a fixed index cost hint and query count. Calibration selected full at width 64 and above for both topologies using only frozen FR1 development timings. Width 64 was a candidate threshold. Selection never used G1 test times.

| Sum of six setting medians per stream, ms | Full | Selective | Original heuristic | Calibrated |
|---|---:|---:|---:|---:|
| Sparse |311.90|193.56|232.73|195.53|
| Dense |642.57|643.93|687.91|623.29|
| Mixed |449.32|363.49|407.61|354.03|
| Shift |470.79|408.54|462.14|399.44|

Steady cost includes change creation, refresh and reads. Selective won five settings including sparse at one read with both fan settings. Full won dense without fan at ten and 100 reads. Fit won the other 17. The original heuristic won none. Fit and fixed methods often choose identical refreshes, making small differences sensitive to noise. Across settings mean cold construction was 12.66–13.00 ms and rebuild 1.94–2.05 ms. Rebuild reuses current leaves and excludes durable crash recovery.

Projections charge cold once, median steady times cycles, plus a rebuild every ten cycles or none, plus measured development refresh fees of 48.4136 or 60.8532 ms per calibration without or with fan. These fees exclude threshold search and deployment. Assume fixed timings and thresholds even when charging repeated calibration. This models cost only. With one fee and no rebuilds, selective/full/heuristic/fit wins are 20/4/0/0 after one and ten cycles, 10/2/0/12 after 100, 6/2/0/16 after 1,000. Charging every ten cycles or every cycle eliminated fit wins at those horizons. Ignoring startup differences, payback against the cheapest other strategy ranged from 12 cycles (dense, fan, 100 reads) to 1,734 (sparse, fan, 100 reads), with seven settings never paying back. The 24 measured sequences per trial are the evidence. The projected horizons are scenarios.

## Claims and limits

| Proposed contribution | Status | Evidence boundary |
|---|---|---|
| Separating eligible evidence volume from reader behavior | Supported within fixtures | Matched rank and context sweep and reader swaps. Small reused catalogs. |
| Progressive correctness advantage | Unsupported | No paired difference. Relative cost depends on ordering and setup. |
| Bitemporal visibility matters | Supported within frozen scope | [Temporal](../results/temporal.json) head-only 64/94, refreshed 81/94, exact and B7 94/94. Fresh lanes only. |
| Incremental execution and indexed lookup reduce total cost | Partial | Density, lifetime and fan-out matter. At [100k](../results/scale100000.json) estimated lookup crossover 20 reads, excluding updates. Larger sizes unexecuted. |
| Robust handling of ambiguity | Partial | [Fifteen prefixes](results/ambiguity.json) each identify two eligible commits, for example thermal relay and thermal relay legacy. The original positive labels assume a preference absent from the prefix. Keep [225/240](../results/robust.json) normalized. A post hoc rule accepting only empty, uncited clarification on these collisions gives 240/240 conditional on reviewer agreement. |
| Safe evidence isolation | Partial | [13 denials](../results/denial.json) and [150 invariant pairs](../results/pairs.json) after filtering. No live provider or concurrent production certification. |
| General QA superiority, numerical transfer, multimodal understanding, live placement or novel algorithm | Unsupported | Weak table scores, [zero verified diagram transfer](../results/documents.json), [simulation only](../results/simulation.json), absent official baseline runs, no independent labels. |

The defensible contribution is a reproducible controlled measurement of acquisition, interpretation and lifecycle tradeoffs under scoped evidence. Repeated subjects, templated language, negative-class balance, observed questions, adapter assumptions, one machine, cached batches, unsupported external categories and post hoc ambiguity analysis limit generalization. No significance or research priority claim. No live enterprise evidence was released.

## Team gates and verification

The inspected public heads match the [FR1 coordination pins](../README.md). No teammate code was merged. All [35 source-grounded cards](../results/public-cards.json) remain unscored. Require a current authorized publication, canonical source IDs, sealed inventory, eligibility and original source references for each card. Recheck provider state and expected values at a declared snapshot. Withhold any question lacking complete coverage.

- Arnold, temporal d23e97a98b4dda9fb4b55f9a4efa1b42e4b07de2, tide-research/docs/c17-integration-guide-arnold.md. Supply Ledger, SqliteIssueSnapshotReader or SqliteSnapshotReader.snapshot_and_fence in one view, coverage, native witnesses, committed epoch, data and policy lineage, mapping and coverage generation. Confirm missing partitions, late changes and replacement invalidate stale reads. Preserve one tide/release.py writer implementation. Confirm locator and extraction versions at geometry 4a45e1624f8b9f467373298aa8a5179b4220b4b2 and document b53dda861addd69ba95ba8a9bae6f2188396bb72 before physical evidence evaluation.
- Antony, c9b6117af5ead71fd25396830b5bacd7dc4cea60, docs/enterprise-acl/c17-integration.md. Confirm both 0006 migrations and 0007, trusted clock and one local SQLite writer. Require authenticated persisted principal, connector permission, current provider proof, certified scopes, policy digest and generation, resource bindings and deadline. Use existing FreshQueryService.prepare, ReleaseStore.seal, recipient-bound claim and acknowledgement. Demonstrate deny and revocation before seal and claim, expiry, changed lineage and application-to-ledger synchronization. A development fixture cannot certify live access.
- Alen owns independent authoring and adjudication under [review.md](review.md). Require separately approved model and provider resources for future baseline work. No A1, guarded A3, A4, vision or distributed activation.

Focused verification passed 11 package tests (six G1 and five FR1), plus 74 strict targeted integration tests with one ReportLab deprecation warning. The latter include five fresh AT01 lanes over 94 checkpoints, 470 comparisons, no guarded credit. FR1 verify.py validated 8,774 paired records, historical hashes, fixtures, baseline and charts. No full application or independent Oracle suite rerun. No tracked code changes. Historical archive SHA-256 ce402523bacb614f3c88596aba461387853e8e9d3dec9516d21ef80fc864cefa. The supplement manifest lists all included files relative to FR1 except itself. The outer archive digest covers that manifest.
