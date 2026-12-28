# Zep, Graphiti and AEKOS · prior-art assessment

27 December 2026 · [Paired study protocol](protocol.md) · [Replay](replay.md) · [Published FR1/G1](../final-research/gap/README.md)

**Conclusion.** Zep is close prior art for the temporal graph and memory portion of the proposal. Retire any first-use claim for two clocks, provenance links, incremental graph changes, contradiction-driven expiry, hybrid search or entity resolution. The narrower AEKOS question is whether scoped, typed execution can maintain correct, explainable findings as source versions, coverage and permissions change, and when the cost is justified. This requires separate tests of acquisition, computation and release. The current implementation provides some of these contracts in different execution paths. It does not establish one certified end-to-end system.

## Evidence boundaries

Read all 12 pages of [Zep v1, 20 January 2025](https://arxiv.org/pdf/2501.13956v1), including the appendix and references. Distinguish the hosted service in that experiment, the [Apache-2.0 Graphiti v1.0.1 source at 946db6bd543ae45aa657bf855afd8d8a64ef1e16](https://github.com/getzep/graphiti/tree/946db6bd543ae45aa657bf855afd8d8a64ef1e16), and [AEKOS e11c2dc7d1f09d222a80a94b78f0b65aa1b89e7b](https://github.com/AwesomeWiz/ekos/tree/e11c2dc7d1f09d222a80a94b78f0b65aa1b89e7b). Graphiti HEAD observed during investigation was 6a2a9daa06ea75c8e6f3aec362aba04273db78a9. All probes used the tagged revision. A capability outside the inspected interfaces remains unverified. No assertion about private Zep service internals follows from the library.

## Paper reading

Sections 2–3 organize memory into message, text or JSON episodes, resolved entities and semantic edges, and community summaries. The message pipeline uses four previous messages, speaker extraction, reflection, name embeddings and lexical candidate retrieval followed by model-assisted resolution. It uses predefined Cypher. Multiple pairwise representations can describe a multi-party fact. Episode references connect assertions to inputs. The appendix specifies separate tasks for entity extraction and identity decisions, relation extraction, fact equivalence and reference-time normalization. Relative dates are interpreted from the message timestamp. Present-tense statements can inherit it. Imprecise dates can be expanded to the start of the day or year, so timestamp precision must be distinguished from evidential precision.

Fact creation and expiry are system-time events. Validity and invalidity describe the world. Overlapping contradictions can shorten validity. The paper emphasizes transaction recency. Current source also orders candidates by effective start. Label propagation builds communities, with a local neighbor plurality update and eventual global refresh because incremental assignments can drift. Summaries use iterative aggregation and searchable community names. Retrieval combines cosine, BM25 and graph expansion. Reranking options include reciprocal rank fusion, diversification, episode frequency, graph distance and cross-encoders. Construction presents facts with their effective ranges, entity summaries and optionally community summaries to an answering model. The paper does not test all those mechanisms independently.

**Reported experiments only, sections 4–5.** The authors used BGE-M3-family embedding and reranking, GPT-4o-mini for construction and GPT-family answering models. The general setup describes 20 relevant results, while section 4.2 describes ten for DMR. Preserve this ambiguity in any replication. The 500 short DMR conversations yielded 94.8% for Zep with GPT-4 Turbo vs 94.4% full context and 93.4% previously reported MemGPT. With GPT-4o-mini, 98.2% vs 98.0% full context. DMR has limited headroom. They did not obtain a usable LongMemEval MemGPT result.

| LongMemEval S, paper table 2 | Full context | Zep | Difference | Reported latency full / Zep |
|---|---:|---:|---:|---:|
| GPT-4o-mini |55.4%|63.8%|+8.4 percentage points|31.3 / 3.20 s|
| GPT-4o |60.2%|71.2%|+11.0 percentage points|28.9 / 2.58 s|

The paper's 18.5% headline is a relative characterization. The displayed GPT-4o scores imply about 18.3% relative improvement. Table 2 shows about 115k vs 1.6k context tokens. The hosted path included network distance. These figures do not provide complete graph construction or maintenance costs. Table 3 shows single-session assistant accuracy dropped for both models, and knowledge updates regressed with mini. Temporal reasoning improved for both. The authors used GPT-4o judging, called out limited mixed business-data benchmarks and proposed future extraction and ontology work. Neither the paper’s models nor these test histories match FR1/G1. No direct performance comparison is justified.

## Implementation comparison

Graphiti paths below are relative to [the pinned graphiti_core](https://github.com/getzep/graphiti/tree/946db6bd543ae45aa657bf855afd8d8a64ef1e16/graphiti_core). AEKOS paths are relative to [tide-research](../..). Line numbers refer to those two revisions.

| Area | Graphiti evidence | AEKOS evidence and assessment |
|---|---|---|
| Representation | nodes.py and edges.py:61–105 carry episode, node, edge, group, source episode IDs and temporal attributes. Optional edge attributes and typed endpoint restrictions exist. | tide/model.py and tide/issue_model.py represent typed, versioned relations, source references and snapshot coordinates. Strong conceptual overlap. A source transaction epoch has a different ordering contract from a wall-clock timestamp. |
| Historical visibility | search/search_filters.py:44–63,99–173 builds predicates on valid_at, invalid_at, created_at, expired_at with AND inside OR groups. graphiti.py:2046–2128 accepts search filters and requires group IDs. | tide/visibility.py visible_versions checks tenant, committed state, known epoch, effective time, fact and source visibility and conflicting versions. tide/evaluator.py:60–78 rejects observation-only ownership as insufficient. A date predicate alone cannot certify a snapshot. |
| Invalidation | utils/maintenance/edge_operations.py:374–472,675,771–839,929,1064–1120 separates candidate search, exact duplicates, decisions, date handling and provenance. Later effective starts can terminate earlier edges even when received first. The Neo4j save query in models/edges/edge_db_queries.py:81–90 merges by UUID and sets properties. | The TIDE ledger represents corrected versions and transaction intervals. Close old knowledge and insert effective segments with new versions. An edge changed in place may need prior versions, a replay or another reconstruction rule to answer earlier knowledge states. Inspecting this write path does not decide every Graphiti storage mode. |
| Incremental updates | graphiti.py:1388–1981 supports single and bulk episodes, resolution and persisted invalidations. utils/maintenance/community_operations.py:18–154 contains clustering and summary construction. The paper's local update heuristic is a separate historical description. | intelligence/knowledge.py:113–160 indexes alternative proof groups and reverse impact. intelligence/incremental.py:20 onward recomputes dirty operators and rechecks eligibility. These are derived values over supplied inputs. No claim that incremental graph updates are new. |
| Provenance | edges.py:80 and edge_operations.py:1101 append episode IDs on deduplication. Episode mentions and removal also appear in graphiti.py:2337 onward. | tide/evaluator.py:74–78 groups all visible witnesses per owner. tide/issue_evaluator.py:159 onward joins resolver paths. intelligence/incremental.py evaluates complete conjunctions, withholds disagreement and selects the first agreeing finding. It does not return every alternative in that object. Evidence attribution differs from proving all required contributors remain eligible. |
| Entity resolution | utils/maintenance/node_operations.py:387–965 includes exact collapse, identity properties, exact names, semantic search, vector reuse and model-assisted decisions. | intelligence/knowledge_execution.py and eligible_snapshot.py bind named records within a supplied scope, can request clarification, and validate record identity. This bounded lookup does not replace open-domain entity extraction. |
| Retrieval | search/search_utils.py:214 implements RRF with zero-based rank and default constant 1. graphiti.py:2046 exposes search methods, scopes and reranking. | benchmarks/final-research/gap/matched.py ranks prefiltered records using lexical, BGE, dependency, fusion and switch controls. Its fusion constant is 60. Both support combinations of retrieval signals. No Graphiti equivalence for FR1 B3 or B5. |
| Query language | Structured output schemas, fixed database queries and typed search filters are real forms of constraint. Graphiti’s retrieved facts may feed deterministic application code. | intelligence/knowledge_plan.py:11–82 builds a typed pipeline and validates intent. knowledge_execution.py:74–101 checks distinctness, integer bounds, matching units and dependency paths. temporal_execution.py:41–61 binds explicit UTC and epoch to four B0 templates. This grammar covers selected questions. It is not a general query compiler. |
| Completeness | The inspected search result and edge-filter APIs express scope and candidates. A missing hit carries no demonstrated certificate of upstream completeness. | tide/evaluator.py:60–78 and issue_evaluator.py:68–103 check query coverage, relation sets, mapping and committed point. intelligence/durable_fresh.py:180–204 separates exact empty, insufficient, conflict and unavailable. Exact emptiness refers to the authorized snapshot only. V3 missing or no search hits cannot be promoted to that status. Source partition and wildcard coverage remain integration dependencies. |
| Adaptive cost | Candidate resolution, graph updates and community maintenance have their own costs. No matched finding-maintenance policy was tested on Graphiti. | intelligence/maintenance_policy.py:13 onward uses topology, arrival and query hints. G1 cycles.py is a separate fitted threshold experiment. [G1 results](../final-research/gap/README.md) found no original heuristic wins and fit won zero of 24 settings through ten cycles after one calibration charge. No universal adaptive advantage. |
| Admission and release | group_ids, cross-group checks in graphiti.py:2218–2329 and endpoint filters are important scope controls. No equivalent provider-certified release was verified in these APIs. Hosted access controls were outside scope. | intelligence/eligible_snapshot.py:44–99 is a fixture issuer with lineage and inventory checks. knowledge_execution.py:176 onward relies on its trusted caller. intelligence/native_turn.py combines clauses and rechecks scope. Separately, durable_fresh.py:153–219 and tide/release.py:226,325–350 seal and recheck a fresh recipient claim inside a single writer. backend/services/fresh_query_service.py:96–108 rechecks the principal. |

**Important correction to the proposed differentiator.** Composite evidence construction and recipient-bound fresh release are individually demonstrated. No verified atomic multi-source composite delivery joins them here. [The existing integration handover](../../docs/research/v3-final-integration-handover.md) explicitly leaves that certification open. Do not describe a combined production guarantee, live provider authorization, guarded reuse or multi-host atomicity.

## Preliminary measurements

### Structured temporal trial

[Runner](temporal.py) · [Raw data](temporal.json). All eleven ownership packets went through the actual TIDE store and policy adapters and matched the independent Oracle, including context. Only the first five are complete and share identical unrestricted synthetic grants. For those five, a disposable embedded Neo4j database received the same four supplied versions, ordered by transaction start. An adapter mapped epochs to increasing UTC days and stored the owner and five-part witness as a projection. The official Graphiti filter builder generated the four half-open predicates. A custom exhaustive Cypher query executed them. All 15 reads over five distinct questions matched the expected owner/witness pairs.

| Effective point | Known epoch | Expected and observed in both projections |
|---|---:|---|
| Jan 1, 2026 |1|No rows before receipt|
| Jan 10 |4|Alice, version 1|
| One microsecond before Jan 10 |5|Alice, version 2|
| Jan 10 |5|Bob, assignment A version 3|
| Jan 10 |6|Bob, assignment A version 3 and assignment B version 1|

Only TIDE certified the empty result here. The graph adapter supplied provenance and already split versions, with no LLM calls. It did not use Graphiti.add_episode, automatic historical reconstruction, provider ACLs or ranked retrieval. No scores for Graphiti on the other six cases. TIDE handled three changes to visibility, an uncommitted epoch, incomplete coverage and unavailable policy. These eleven cases are a subset of prior AT01 coverage.

Neo4j startup was 44.97 s. Four individual adapter inserts took 13,474 / 487 / 267 / 21 ms, including first-use compilation. First read took 2,902 ms. Median of ten follow-up reads after excluding each case's first was 10.20 ms. The TIDE adapter includes fixture creation, policy and evaluation. Its first five times ranged from 192 to 263 ms. No speed ratio is meaningful. Timings are exploratory on a shared host with overlapping jobs. These are writes of supplied versions, not per-event end-to-end incremental maintenance.

**Mutation probe.** The real apply_temporal_invalidation helper received an explicit contradiction. Starts 1 then 10 closed the old edge at 10. Starts 10 then 1 closed the incoming edge at 10. Equal starts left both open. This result concerns the helper after candidate selection. It establishes neither a failure of the full resolver nor absence of alternative history mechanisms. In particular, if an in-place update sets both an earlier valid end and a later system expiry, mechanically intersecting the four fields can exclude the former belief when asked about a later effective date as known before correction. Retaining original versions solved that example in the supplied-version arm. Test automatic ingestion independently before making an equivalence claim.

### Local generation

[Runner](extraction.py) · [Observations](extraction.json). Official extract_nodes and extract_edges used the pinned Graphiti prompt runtime and generic OpenAI-compatible client pointed exclusively to local Ollama 0.40.25 and Qwen3:1.7b. Two synthetic text episodes produced Alice/Payments and Bob/Alice/Payments entities and OWNS fact strings with Jan 1 and Jan 10 effective dates. Four successful model requests reported 5,097 prompt and 2,209 completion tokens. Wall times were 52.52 and 25.63 s for the two extraction pipelines. This checks text and date extraction, not endpoint direction, deduplication, persisted correction or answer accuracy. The synthetic messages are a separate workload from the versioned projection. No ingestion-to-answer latency was measured.

### LongMemEval

[Authors' code and protocol](https://github.com/xiaowu0162/LongMemEval/tree/9e0b455f4ef0e2ab8f2e582289761153549043fc) · [cleaned corpus](https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned/tree/98d7416c24c778c2fee6e6f3006e7a073259d48f) · [pilot](lme.py) · [raw ranks](lme-results.json).

The evidence-only file has 500 questions covering information extraction, reasoning across sessions, temporal reasoning, knowledge updates and abstention. Six category counts were 133 temporal, 133 multi-session, 78 update, 70 single-user, 56 single-assistant and 30 preference. Abstention is cross-cutting. The cleaned release postdates the Zep v1 experiments.

We pooled 22 evidence sessions for the first two answerable questions per category. Every other selected session acted as a potential distractor. Ranking used only the original question and role/content text. No date metadata, gold answers or turn flags entered ranking. The metric counts questions with **every** required session retrieved.

| Ranker | @1 | @3 | @5 | @10 |
|---|---:|---:|---:|---:|
| FR1 BM25 |4|10|11|11|
| Local BGE |4|9|9|9|
| Graphiti RRF default over those lists |4|11|11|11|
| FR1-style RRF over those lists |4|9|9|11|

All denominators are 12. The two fusion policies differ in rank constant and tie order. This isolates a small component-level difference. The corpus was constructed using evidence sessions and BGE may truncate long texts. It is neither official S retrieval nor answer evaluation. Local BGE-base-en-v1.5 via an EmbedderClient adapter encoded 22 sessions and 12 queries in 62.79 s after 3.09 s setup. No model judge ran.

## Decision and revised contribution

Proceed with independent structured-fact and retrieval experiments under the [paired protocol](protocol.md). Local Graphiti components work. A full run still needs an authenticated disposable Bolt service and driver/index round trip, explicit local embedding dimensions, local reranker or approved non-model ranking recipe, verified extraction and contradiction handling over longer histories, and a qualified same-input AEKOS ingestion path. No active Bolt service was seen at 7687. We used installed embedded libraries with temporary data only. No paid, remote or production resources were used for inference. The original Zep service, models and evaluator are unreplicated.

**Proposed paper wording.** We study how coverage-aware temporal queries, typed evidence transformations and permission-sensitive maintenance interact under corrections. We measure the consequences of changing acquisition budgets, contributor availability, effective and observation time, and workload lifetime. The evaluated mechanisms include scoped empty-result semantics, alternative proof handling and a separate single-host recipient claim. We report limits on external transfer and leave end-to-end composite certification and comparative advantage open.

Position this as a scoped integration and measurement contribution. The [existing related work](../final-research/references.md) already covers database provenance, incremental maintenance and retrieval. Establishing novelty beyond those literatures needs additional comparison. No general superiority or first-of-kind conclusion is justified.
