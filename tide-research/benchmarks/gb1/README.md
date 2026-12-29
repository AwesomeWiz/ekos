# GB-1 · Graphiti and AEKOS controlled comparison

**Controlled comparator ready. No production or genuine-enterprise qualification.** The main finding is sensitivity to query planning. On the same 100K ownership workload the default SQLite plan used a transaction-time range. Gathering statistics changed it to an already present service-key index. Reporting only one plan would reverse the observed ordering relative to Cypher. The tests establish feasibility on a synthetic single-source projection, not general superiority.

[Interactive results](results.html) · [Environment, commands and independent handover](REPLAY.md) · [stage costs](summary.csv) · [per-operation distributions](distributions.csv) · [model accounting](model-summary.json) · [inventory](manifest.sha256)

## What ran

|Operation|A · official Graphiti v1.0.1|B · indexed Neo4j adapter|C · AEKOS d48e4a3|
|---|---|---|---|
|Raw text and update|Graphiti.add_episode twice with original timestamps, local Qwen extraction and cached BGE|Structured versions supplied directly|Structured versions supplied directly. No qualified matching raw text issuer|
|Retrieval and generation|Graphiti.search over edges with default hybrid methods and RRF. Separate local application answer call|Exhaustive Cypher. No model|Fresh deterministic SQLite/TIDE or V3. No model|
|Entity and metadata|Outside raw pilot|Unique scoped entity names and IDs, indexed entity properties|V3 captured records with the same metadata and compiler|
|Authorship, committer, both dates, SHA|Unscored|Five typed projections|Five metadata lookups|
|Ownership, as-of, known-at, correction|Direct native observation discussed separately|Official Graphiti date-filter generator plus scoped RELATES_TO enumeration and supplied transaction images|Ledger.commit, SqliteSnapshotReader, service_owners and fresh evaluate|
|Exact count and threshold|Unscored|count DISTINCT owner and >=2. Named commit count separately|Count and threshold adapter on fresh owner rows. Native named count in V3|
|Two-hop|Unscored|Two indexed ownership reads per path where applicable. One bounded Cypher path on dependency records|Repeated fresh ownership reads or V3 two-hop operator|
|Alternative proofs|Episode references retained|All active allowed source and fact revisions, including distinct proofs of the same owner|Complete ownership witnesses|
|Permission, empty, unknown|No enterprise authority trial|Synthetic denied-resource filter and common admission checks|Read policy, single registry coverage fixture and same admission checks|
|Composite release, enterprise scope, cross-source absence|Excluded|Excluded|Excluded|

A uses [official.py](official.py), [engine.py](engine.py) and the pinned library. The local OpenAI-compatible client does not contact OpenAI. The benchmark supplies a normalized BGE embedding wrapper and prohibits paid fallback. RRF uses no external reranker. The answer call belongs to the benchmark application. Do not attribute it to a native Zep answer service.

B uses [structured.py](structured.py), a compact Graphiti-shaped projection, native filter construction and a benchmark-maintained writer. It does not call Graphiti extraction or implement its entire storage schema. Version images, exact operations, policy filtering and aggregation are adapters. The temporal store carries Entity endpoints, RELATES_TO identifiers, group, relation, source versions, episode locators and all four date fields. Unique node and relationship keys support lookup and closure. Node keys are unique in the one disposable group. No shared production namespace is implied. The metadata study uses scoped entity indexes, V3's parser for both arms, exact Cypher property and count operations and an explicit length-two path. It is not a test of NL interpretation by Graphiti.

C uses the published application modules in a private test process. No public dispatch, receipt, issuer or automatic grant. The statistics variant uses SQLite ANALYZE after all writes and before requests on a new disposable ledger. Both TIDE variants use the same code and migrations. No change to the AEKOS indexes or optimizer hints. This variant is a post-hoc diagnostic.

## A · ingestion, retrieval, local reader

[Recorded official run](official-local.json). The same synthetic registry reported Alice effective January 1 and later Bob effective January 10. The second episode arrived January 15. Graphiti created two nodes and one edge in the first result and returned three nodes and two edges in the second. Retrieval returned Alice with end January 10 and Bob with start January 10, linked to their respective episode IDs in all three searches. No top-k parity claim follows from two inputs.

- Database startup 32.29 s, encoder load 1.91 s and schema call 4.39 s. Episode calls 32.74 and 72.12 s, with two and four LLM calls. Three retrievals 1068.6, 513.1 and 609.5 ms. No LLM calls during these searches. Embedding batch timings are separate in the raw record.
- The primary application reader produced **empty content** after 5.00 s and 256 generated tokens. A successful HTTP response is not a correct answer. Across ingestion and that call there were seven completions with 6,980 input and 4,017 output tokens. The search records contain evidence even when final text is empty.
- [Post-hoc reader sensitivity](reader.json) used the same two retrieved records and prompt, the native Ollama chat endpoint with thinking off and the same generation cap. Three outputs named Bob and cited both episode UUIDs. Median 2.278 s, 804 total prompt and 474 generated tokens. This changes API and reasoning settings. It is a reader-only diagnostic on one repeated question, not a replacement for the primary failure.
- [First failed attempt](official.json) remains separate. Full-text index population hit filesystem access denial in the OS temporary directory. The first BGE wrapper also nested a one-element list. The retry used an accessible dedicated scratch location, explicitly waited for indexes and handled one-element query lists. Neither a service database nor a real credential was used. Failed-attempt calls are in their own raw file.

### Direct Cypher on the native store

A [second full ingestion](native-direct.json) ran against another authenticated empty database. [direct.py](direct.py) adds no facts or labels. After each episode it queries all RELATES_TO edges in the isolated group using the official effective interval filters. An extra group index is included in elapsed time. For each prefix the same three dates were queried six times. Both subject, relation, object and the complete single episode reference matched on 36/36 observations, six distinct settings. Warm medians excluding each date's first query were 29.26 and 15.17 ms. The client uses Bolt here, unlike the embedded structured arm.

|Episodes observed|Jan 9|Jan 10|Jan 16|
|---|---|---|---|
|Initial Jan 2 report|Alice|Alice|Alice|
|Including Jan 15 correction|Alice|Bob|Bob|

The original edge acquired an effective end of Jan 10 and a processing-time expiry. Its previous open-ended state is recorded in the first prefix. The stored creation and expiry timestamps reflect processing in December, not the January input dates. Filtering only the final stored image at an earlier observation time cannot in general restore an overwritten end field. These data verify prefix behavior, not arbitrary transaction-time replay or the absence of other reconstruction methods.

The second process took 354.66 s from main entry through shutdown and cleanup, including 136.84 s database startup. CPU 178.72 s, peak working set 1,161,555,968 bytes excluding the separate Ollama server. Six model calls used 6,718 prompt and 3,993 completion tokens. No model ran during the direct reads. These costs belong to a separate run without answer generation.

## B and C · matched structured results

[Generator and hand-authored development labels](workload.py). Same ordered batches, two UTC coordinates and immutable IDs. Epoch k maps monotonically to January k for Graphiti's created and expired times. These are synthetic observation coordinates independent of effective dates. Intervals include starts and exclude ends. Replay initially inserts Alice and unrelated rows, closes her known version and inserts its bounded correction plus Bob, then a second Bob proof, then a same-start correction to Dana. Sparse and dense updates replace 0.1% and 10% of initial rows in disjoint ranges. The two-hop check includes first-hop evidence for the dead-end candidate. Counts deduplicate owners without discarding distinct witnesses. All historical queries run after the updates. They test historical reconstruction from supplied changes, not automatic contradiction discovery.

Each arm ran three fresh databases at 1K and two each at 10K and 100K. Each database executed 13 eligible query specifications once and then five more times with rotated order. **78/78 value and witness checks per database**. The 546 observations per configuration reuse 13 specifications and seven fixtures. No independent sample-size claim. In addition, missing coverage and unavailable authority stopped in a common guard in all 12 checks per database. They did not reach an engine and are excluded from latency and accuracy denominators. Revocation masks the Bob resource on an otherwise identical query. Verified absence uses a known complete synthetic domain. No Q-C1 or C-02 remediation follows from this restriction.

Warm milliseconds below are the range of per-process medians over 65 calls, excluding guard-only cases. First execution and p95 are in the CSV files. Each lifecycle spans startup, schema, data generation and hashing, writes, verification, queries and shutdown within the harness. It excludes process launch, shared module imports, final serialization and deletion. It is not a browser or ingestion-to-user metric.

|Initial records|B Cypher|C default TIDE|C with statistics|
|---:|---:|---:|---:|
|1,000|4.35–5.52|2.14–4.61|1.61–2.76|
|10,000|6.51–8.55|9.68–12.38|1.41–1.88|
|100,000|4.22–5.34|71.64–107.59|1.69–1.69|

At 100K the statistics pass cost 264–303 ms including plan inspection. EXPLAIN QUERY PLAN changed from ix_fact_versions_known to ix_fact_versions_k1. Timing is sensitive to workload and host conditions. Even pre-ANALYZE load and update times vary substantially across runs. Do not attribute earlier writes to later statistics collection.

|100K measured cost|B Cypher|C default|C with statistics|
|---|---:|---:|---:|
|Lifecycle, s|59.08–89.66|28.44–48.19|22.16–23.30|
|Initial load, s|20.57–21.33|19.28–27.69|18.41–19.76|
|Historical correction, ms|1796–2018|23–34|33–34|
|100 replacements, ms|607–914|36–48|40–49|
|10,000 replacements, s|2.74–3.36|1.95–9.32|2.18–2.39|
|Process CPU, s|156.7–174.9|27.5–43.2|21.6–22.4|
|Process peak working set, decimal MB|1557–1567|152–154|151–152|
|Files after clean shutdown, decimal MB|108.25|42.47|42.47|

Neo4j startup includes JVM initialization. Constraint and schema creation at 100K cost 2.66–6.84 s. TIDE creates indexes during migration inside startup. Both pay index population during writes. File totals include Neo4j system databases and logs, and are not a pure logical index-size comparison. CPU includes worker threads in the process. First use includes compilation and cache warming. No compiler-only time was inferred. No model calls or inference tokens were used by either structured arm.

**Metadata pilot.** [metadata.py](metadata.py) used a matched 32-record domain with three linked targets. Both sides returned all eight expected decisions and citation sets across six passes (48/48 each), including one missing-name refusal per pass. Warm median and p95 were 5.19 and 13.58 ms for B, 6.27 and 9.95 ms for V3. B returned typed values. C rendered text and checked references. Grading checks the expected value and exact locator set, not stylistic quality. The 256-item V3 plan ceiling was preserved. There is no large-domain metadata claim. The 100K findings apply only to ownership with bounded fan-out and larger distractor sets.

## Limits and next decision

The two original 1K development records graph1000.json and tide1000.json used a list-order-sensitive witness check. Each flagged the same six repeats of the two-hop case. The proof sets were identical. The scorer now sorts both lists, retaining multiplicity and preserving the expected labels. All summarized runs were rerun from scratch. These original records stay outside the 23-row summary.

The pilot is descriptive, post-hoc and hardware-specific. Query compilation, Python/JVM crossings, connection startup, durability, application checks and output rendering differ. We did not randomize the full trial order or guarantee an idle host. The Graphiti text trial and deterministic workloads have different inputs and denominators. Do not compare their latencies directly. The [earlier proposed study](../zep-review/protocol.md) still requires independently sealed scenes, matched raw ingestion, authorization and full lifecycle accounting through release. Historical observations and original failures are preserved. No production branch, ACL, CI workflow, AT01 fixture, Oracle, research baseline or protocol was changed.

**GO** for controlled replay and independent preparation. **NO-GO** for a live enterprise score or a comparative superiority claim. Arnold's source-qualified coverage and instance namespace, Antony's current delegated inventory and transitive recipient-bound release, and independent mapping and compiler agreement remain open. No production A1, guarded A3, A4, genuine V3 or remote inference was enabled. See [REPLAY.md](REPLAY.md) for the separate evaluation procedure.
