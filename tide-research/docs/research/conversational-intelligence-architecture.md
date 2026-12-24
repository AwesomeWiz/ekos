# Conversational intelligence architecture

The Phase 2 master specification sections 4, 9, 17 and 18 require typed exact execution separated from approximate reasoning, authorization before use, bounded local models, provenance and jointly reviewed shared contracts. The TIDE research specification governs exact results and independent verification. The production gate is unchanged.

## Implemented increment

Ingestion carries author login/ID, committer login/ID, author/committer dates, PR number, creator, state and lifecycle dates. Null fields stay absent. The existing canonical resource identity remains identical for the same native object. Since the full normalized data contributes to projection_id, any change in evidence-bearing metadata produces a new immutable projection. Repeated ingestion of the same projection uses existing deterministic storage IDs. Original GitHub commit/PR references are the existing canonical provider URLs. Provider dates are observations and imply no temporal coverage.

The legacy application chat path still uses retrieve_knowledge and the existing current-grant checks. Evidence records are JSON objects with numbered refs, source, type, title, repository, source link and content. Provider metadata is whitelisted by type. Internal principal, resource and projection identifiers remain outside the prompt. The model is instructed to keep roles, dates and provenance distinct and treat source text as data. The existing source list represents retrieved candidates. Free-form text remains unverified and public release is outside this increment.

The new research-only intelligence/conversation.py accepts an independently bound R5 Request and an existing R2 Registry plus a trusted artifact reader and current policy. R2 plans eligible retrieval capabilities and collects evidence. R5 verifies typed observations and complete lineage, detects conflicts, and applies context limits. The wrapper requires the returned artifacts to match the selected immutable Evidence objects, checks complete resource/fact scope before and after R5, and formats supported field observations into short sentences with citations from actual findings. It withholds exact and historical requests. These continue through the existing typed durable fresh service. Other structured verified finding types remain internal. No HTTP route or application authority is added.

## Target architecture and contract boundary

| Intent | Strategy | Release condition |
|---|---|---|
| Direct field | Entity/field binding then lexical + semantic candidates, R5 typed verification | Current verified value and cited source |
| Explanation, summary | Bounded document needs, R5 claim assessment | Verified claims only; unsupported claims excluded |
| Multi-source synthesis | Decompose into independent needs, collect diverse evidence | Per-claim coverage and authorized lineage |
| Dependencies | Native scoped graph edges or reviewed geometry | Explicit endpoints/edge authorization |
| Historical, exact count | Typed TIDE template and certified snapshot | C-17 seal + authenticated claim; no approximate fallback |
| Comparison | Typed fields with units/time basis, R5 comparison | Comparable values and explicit coverage |
| Ambiguous or absent | Clarify or abstain | No model-created claims |

The existing UnifiedIntelligence requires a trusted catalog, needs, claims, authority, and registered capabilities. It cannot safely turn arbitrary public question text into executable typed tasks today. Entity resolution, plan validation, source routing and certified release must converge at one seam with Antony and Arnold. Do not use a model's generated tenant or scope, or previous responses, as evidence. Existing R4 draft selection does not verify semantic truth.

For continuity, retain bounded **user** utterances and resolved referent identifiers (with a current principal/tenant binding). A follow-up re-resolves against the fresh authorized catalog and reads current sources. Previous result text, stale projections and cached citations are excluded from new model context. A missing or multiple referent requires clarification. The current controlled API supports repeated independently rebound turns, demonstrated with an annotated follow-up. Persistent conversation storage, automatic reference resolution and UI claim attribution are pending. The server needs an agreed key for publication, policy generation, and model-visible context plus a delivery/revocation boundary before implementing them.

Retrieval strategy evaluation precedes a production ranking change. Source words such as Slack may describe content rather than request a provider filter. Keep provider intent separate from topic tokens in the future catalog. Graph expansion must apply the existing edge-and-endpoint authorization before candidates enter ranking. Deduplication is by source lineage and exact locator, with context costs measured by the R4/R5 budget interfaces. Ranking relevance is a heuristic, never a probability of truth.

The guide's hard token overlap guard and demo-specific model output enum are excluded from the engineering branch. The current controlled typed binding assumes independently reviewed labels/observations and current authorized scope. A provider still needs actual qualification on held-out data before natural-language binding or free-form generation may become a public capability.
