# CB-3 · Matched reasoning and research closure

**The raw-text gap remains.** The tested V3 route captured and restored the text but supplied no exact business answers. It returned 51 missing and nine temporal outcomes. Neither deterministic numbers nor fresh TIDE ownership could be evaluated with certified facts from these texts. We did not hand-author those facts. The question set tests raw-text reach, not structured execution accuracy.

[Protocol and caveats](METHOD.md) · [Replay](REPLAY.md) · [Task scores](scores.csv) · [All paired decisions](pairs.csv) · [Resource costs](costs.csv) · [Shared work allocations](allocations.csv) · [Claim matrix](CLAIMS.md) · [Two patch reviews](PATCHES.md) · [Paper input hashes](manuscript.sha256)

## Answers by category

Counts correct. Abstention requires unknown for the three missing and three ambiguous cases. Dashes indicate no run. Each row uses the same questions within each column. Native statuses are displayed separately because they are not model answers.

|Path|Historical /12|Relations /6|Numeric /6|Abstain /6|Controlled /30|Hotpot /20|TAT /10|All /60|
|---|---:|---:|---:|---:|---:|---:|---:|---:|
|V3 lexical control + Qwen|8|5|4|6|23|7|1|31|
|BM25|8|5|4|6|23|10|1|34|
|BGE|8|5|3|4|20|7|1|28|
|Rank fusion|8|5|5|6|24|7|1|32|
|Microsoft Basic Search context|9|6|4|6|25|4|1|30|
|LightRAG naive|6|5|2|6|19|7|1|27|
|Graphiti RRF, incomplete ingestion|4|1|1|6|12|—|—|—|
|LightRAG hybrid|5|0|2|5|12|—|—|—|

These are 60 unique questions across 31 corpora, 420 model answers and 60 additional native attempts. No hidden evaluation labels. Correctness uses the same local reader and answer normalization, with strict decimal scoring for numbers. These are not official leaderboard scores.

BM25 had 34/60 matches (descriptive 95% Wilson interval 44.1–68.4%). On the controlled stratum, Microsoft basic had three exclusive successes against one exclusive BM25 success. On the external stratum BM25 had seven exclusive successes against one for Microsoft. BM25 and the V3 lexical control agreed on 22 correct controlled items and each uniquely matched one more. The two graph paths shared eight correct answers and each uniquely matched four. Data volume, shared subjects, order and ingestion failures preclude general ranking.

## Retrieval, grounding and latency

|Path|Required IDs seen|Supported / emitted citations|Supported / required|Exact citation sets|Wrong commitments|Median / P95 seconds|
|---|---:|---:|---:|---:|---:|---:|
|Lexical control|58/82|27/61|27/82|9/60|20|2.19 / 40.75|
|BM25|75/82|41/67|41/82|16/60|22|0.70 / 3.72|
|BGE|79/82|40/65|40/82|14/60|29|1.10 / 4.29|
|Fusion|77/82|41/69|41/82|17/60|24|0.92 / 3.63|
|Microsoft basic|79/82|49/70|49/82|22/60|26|1.40 / 4.57|
|LightRAG naive|79/82|17/64|17/82|9/60|29|1.59 / 4.31|
|Graphiti, controlled only|14/30|7/31|7/30|3/30|12|1.06 / 4.52|
|LightRAG hybrid, controlled only|15/30|3/25|3/30|3/30|13|3.73 / 5.80|

The five shared-ranking arms all exposed 30/30 required controlled IDs. Answer correctness still ranged from 19 to 25. ID visibility does not demonstrate passage entailment. The reader often cited wrong IDs or answered incorrectly despite visible sources. All six generated external paths matched only one arithmetic answer each. No exact arithmetic advantage is established for V3 on raw tables.

## Cost and failures

* Native capture and calls took 6.48 s total. The lexical control took 626.57 s including waits on the local inference service during Graphiti work. The unusually high P95 should not be used as isolated lexical latency.
* The five shared-index paths took 867.67 s together, 817.89 client CPU seconds and 1,035 MiB peak working set. BGE document embeddings took 440.25 s versus 0.051 s for BM25 construction. There were 300 reader calls using 130,634 input and 3,993 output tokens. Per-arm charged work and task-level counts are in the linked CSVs.
* Graphiti took 994.75 s, 269.14 client CPU seconds and 1,445 MiB peak. Writes took 864.20 s. Nodes/edges per completed add_episode were 6/3, 4/3, 4/3 and 5/0. Both Orchid writes timed out. Cancellation generated unawaited-search warnings. A timeout does not prove rollback. Only acknowledged UUIDs were mapped. All 30 questions were attempted, including those affected by ingestion failure. Recorded extraction calls numbered 27 with 32,057 prompt and 28,190 completion tokens, excluding any unreported cancelled work. The 30 answer calls used 7,488 and 350. Treat this as a failure-inclusive pipeline observation, never as a clean full-index retrieval comparison.
* LightRAG hybrid took 210.26 s, 69.36 client CPU seconds and 704 MiB peak. The six insertions took 53.29 s and produced 20 graph labels. Its 36 extraction and keyword calls used 30,223 input and 2,572 output tokens. Its 30 reader calls used 22,735 and 365. The relationship result was zero of six.
* Whole-run costs are client measurements. Graphiti timings include JVM initialization but omit module import time before common initialization. The shared-index and hybrid paths include encoder loading. Ollama resource use is not separately metered. No CPU, memory or speed superiority follows.

**Disposition.** Close controlled AI benchmarking here. Carry forward the negative results, retain the typed and raw tracks separately, and use the matrix for the systems paper. Keep CB-3 local until separately reviewed. Continue independent authoring under G1 custody. Genuine integration requires source-specific completeness, collision-free identity and independently certified contributor authorization and recipient release. No production flags changed.
