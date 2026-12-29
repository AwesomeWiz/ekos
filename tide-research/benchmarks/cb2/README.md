# CB-2 · Decoding and local reasoning

Research base [60a9860](https://github.com/AwesomeWiz/ekos/commit/60a9860905475b2c0b0ac4d6b2033324a0383078). Application d48e4a3028c49d52b6aedef42f987120929e05a9. Controlled results only.

## Decoding

[All ablations and allocations](profiles.md) · [Raw measurements](profile.json) · [Candidate patch](identifier.patch) · [Replay](REPLAY.md)

CB-1 stands. Direct SQLite was faster on the same ledger and DuckDB had the shortest 100K lifecycle. CB-2 isolates candidate decoding on smaller stores with 200 distractors. Its numbers cannot be subtracted from the earlier 66.01 ms stage measurement. 

The first 1,000-fact baseline cProfile trace recorded 9,000 calls to validate_identifier with 92.8 ms cumulative inside 184.4 ms of instrumented decode_version. The per-character Python generator ran 58,440 times. Validated immutable FactReference, Ownership, SourceReference and FactVersion construction repeatedly crosses this path. cProfile inflates these absolute times. JSON field parsing, two additional array loads per fact and sorting of additional provenance remain. Content hashing and canonical encoding happen outside the timed decoder.

One candidate replaces the common exact-str no-control scan with a precompiled character-class search. All checks for type, emptiness and surrounding whitespace remain. A control hit or str subclass uses the original path. No normalization, identifier rewriting, permission changes or protected caches. A second ablation recognized exact empty JSON arrays. Its 1,000-fact decode was 60.825 ms and the combined version took 47.021 ms with worse full response time than the identifier-only path. **decode.patch is the rejected combined ablation. Only identifier.patch is a review candidate.**

|Witnesses|Decode original → candidate ms|Full request original → candidate ms|
|---|---:|---:|
|10|0.599 → 0.542|3.800 → 4.039|
|100|6.005 → 5.197|11.716 → 12.440|
|1,000|57.036 → 47.734|80.680 → 71.498|
|Held 1,000 eligible|63.583 → 48.091|93.599 → 67.604|

Three processes per variant in rotated orders. Each reports one warmup and eight measured pairs per case. Held variants use distinct Unicode owners, a denied resource and an extra supported fact. This is a separate synthetic distribution, not a blind independent gold set. One-row reads were mixed, including 3.055 → 3.496 ms at the smallest regular scale and 3.028 → 4.003 ms at the largest. At 1,000 ordinary facts median traced peak went from 429,452 to 427,402 bytes and retained blocks from 7,073 to 7,031. No material memory saving established. Tracing covers one separate live decoded batch, not lifetime allocation churn.

The 12 processes matched encoded native facts and response digests across all 12 cases. All 1,296 paired sample iterations checked equality with their local baseline. Full request here means CB-1 fresh ownership execution through sorted answer and witness JSON, excluding sample grading and release. Encoded row comparison includes source and additional provenance, intervals and identity. The standalone decoder sees pre-policy candidates. The fresh execution applies the controlled policy. No production release was attempted.

The identifier-only patch passed 131 tests with one preserved strict Q-C1 xfail across ledger, strict AT01 integration, release, guarded release, validity certification and coverage registry. Two earlier harness configurations failed because spawned workers could not import the test module and one copy omitted the adjacent Oracle package. The passing copy preserves the source layout and uses pytest's normal import mode. No test was removed. C-02 remains outside this targeted run. GB-2 maintenance remains separate. Hold deployment pending representative mixed-load and independent review.

## Local external systems

[Matched raw-text pilot](ai.json) · [Separate LightRAG graph run](graph.json)

The matched pilot uses official Microsoft GraphRAG 3.3.0 BasicSearchContext and LightRAG 1.5.8 naive_query in context-only mode. A common in-memory normalized BGE adapter ranks complete original passages, followed by each package's context builder and a common local Qwen reader. No manually extracted facts were supplied. This tests context paths, not Microsoft community detection, global search or a comparative graph-indexing pipeline. Raw TIDE QA is unscored. No independent labels were used.

|Metric|Microsoft basic|LightRAG naive|
|---|---:|---:|
|External short-answer matches|1/4|1/4|
|Synthetic history matches|4/5|3/5|
|Appropriate abstentions|2/2|1/2|
|Relevant source labels present|11/11|11/11|
|Supported cited IDs / cited IDs|5/10|2/8|
|Exact citation sets including empty|2/9|2/9|
|Median end-to-end request s|0.712|1.196|
|Index s including append|24.143|24.525|
|History append s|0.640|0.560|
|Nine calls, input / output tokens|2,364 / 124|3,628 / 128|

Both answered the first HotpotQA comparison correctly, missed the bridge question and missed both TAT-QA questions. These are fixed diagnostic examples using the first two cached distractor records and questions 1 and 5 of the first development table, with original evidence. The TAT-QA table is serialized by rows. Supporting sentence titles are mapped to document IDs and table use is inferred from answer_from. The reader receives no answer or evidence labels beyond ordinal source IDs. Score uses local normalized string equality, including numeric text, without the official TAT-QA scale scorer or HotpotQA joint F1. No dataset-wide accuracy claim. Presence of an ID in context does not prove full supporting sentence retention. Some cases fit entirely in top four. Citation scoring intersects unique parsed SRC numbers with expected and present sources. It cannot assess entailment or unparseable references. A correct abstention with citations can fail the citation test.

The shared process took 99.89 s including 29.23 s startup, 122.31 CPU seconds and 1,159,569,408 peak working-set bytes. Microsoft always ran first for each group. Wrappers, prompt lengths, caching and truncation differ. A 4,096-token window, greedy local generation and 112 output token cap were shared. BGE uses its own truncation limit. Measurements include client wait for Ollama but exclude server CPU and memory. No per-system resource ranking is justified.

### Official LightRAG hybrid graph pilot

The separate graph run inserted the initial memo in 7.30 s and three subsequent statements in 8.27 s, growing from one to ten graph labels. Five hybrid queries took 7.38, 3.93, 3.28, 2.83 and 3.94 s. 12 model calls used 12,586 prompt and 866 completion tokens. Wall 70.92 s, client CPU 36.63 s, peak 1,064,517,632 bytes. Graph responses and stage counters are retained. The PowerShell stderr wrapper reported a nonzero status despite the complete artifact written after finalization. This is an observed smoke run, not a clean exit certification.

Manual final-answer review found 2/5 correct. It refused to extend the correction to January 20, concluded Ravi managed himself despite citing Marta, identified Inez correctly with history0, correctly abstained on the missing budget, and invented a sole reviewer. Appropriate abstention 1/2. The first two reference lists contained the relevant update plus the initial memo but their conclusions failed. The reviewer answer cited the update despite contradicting it. No scored graph retrieval recall because ranked graph evidence was not captured. Different chunking, prompts and budgets prevent ranking this arm against the two matched contexts.

## Scope and prior evidence

[FR1](../final-research/README.md) recorded 120/150 BM25, 114/150 BGE and 118/150 rank-fusion decisions. [GB-1](../gb1/README.md) retained all episode references on three Graphiti searches and 48/48 V3 metadata decisions and citations on a separate prepared domain. These are historical findings only. [CB-1](../cb1/README.md) remains the structured comparator. Neither its speed nor its complete structured proofs establish raw-document reasoning ability.

[OpenSPG KAG](https://github.com/OpenSPG/KAG) is Apache-2.0 but its documented local service stack needs Docker Compose, unavailable here. [Temporal-GraphRAG](https://github.com/hanjiale/Temporal-GraphRAG) exposes ECT-QA questions and corpus but still has no verified repository license. Both are held pending appropriate provisioning or explicit reuse terms. [Microsoft GraphRAG](https://github.com/microsoft/graphrag) and [LightRAG](https://github.com/HKUDS/LightRAG) are MIT. Their official public packages ran locally. No new model weights or paid calls. No full-system superiority, production readiness or novelty claim.
