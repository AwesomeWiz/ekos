# NR1 · specification of the decision problem

This is a mathematical reference model for a research comparison. It adds no output type to TIDE. The word certificate denotes checkable evidence relative to trusted issuers. It does not prove that an issuer told the truth.

## Scope and state

At a read cut b fix tenant h, authenticated recipient p, valid instant v, committed data epoch t, current authority instant r, typed query q with versioned template and parameters, source catalog, publication identifiers, mapping and schema versions, coverage generation, policy generation, data and policy lineages, trustworthy sequence checkpoints and lease deadlines. Write this vector as B. Principal authority is current at dispatch even for old t. No untrusted query parameter selects p. For multi-source data use a certified consistent vector of per-source cuts or return unavailable. Sorting wall-clock timestamps from unrelated sources does not create such a cut.

The state contains immutable versioned positive records F, qualified negative attestations N, completeness statements C, an authorized finite candidate domain D for each predicate, authority decisions A over facts, native resources, issuers and disclosure classes, and an integrity ledger J. The finite domains are supplied independently of hidden data. D includes every ground candidate that can contribute under the admissible policy and query. Unknown identities require safe public bounds or a wider domain. Never infer D from the rows just retrieved. Without a defensible envelope the general finite upper endpoint is unavailable. A positive existential witness may still suffice under monotone semantics and independently established integrity.

An effective version f passes time exactly when

    f.valid_from <= v < f.valid_to  and  f.tx_from <= t < f.tx_to.

An absent end means infinity. Require t at or below the trusted committed frontier and require the source history needed for the selected cut. Distinguish ledger invariants for impossible versions from legitimate later corrections. Observation-only claims cannot manufacture effective intervals. Admit facts only through a trusted filter for h, p, publication, native source version and every required resource. A definitely denied fact contributes neither a positive nor a possible fact to this authorized query. Unknown policy is never a denial. Do not use denied facts for public bounds, errors, conflict detection or provenance. If visibility of possible inputs cannot be determined, stop or compute an explicitly approved coarser envelope without hidden identifiers. The priced model below uses the stop rule.

A completeness statement is scoped to issuer, source and partition, publication, relation, predicate and key range, valid interval, committed observation range, schema/mapping, native inventory frontier and an authorized projection contract. Its meaning is that **all** visible matching records for that scope are present at B. A certificate for an unfiltered source can be projected only by a trusted complete filter. A certificate scoped to yesterday's grants needs revalidation on expansion. A stale page, hit count, watermark alone or absent search hit has no closure semantics. A complete slice that contains a record of ambiguous membership cannot certify that the record fails the predicate. Keep such candidates unresolved or fail the B0 admission check.

The reference input assumes accurate current issuer statements, trustworthy order and cut identifiers, closed source routing, complete update routing or an authoritative validation barrier, and a fail-closed clock. Underlying data for each principal are a projection. Absence in that projection is never a claim about a hidden global universe.

## Exact fragment

Use a finite typed grounding of fixed positive unions of conjunctive queries with equality, deterministic total selections, set projection and canonical distinct keys. Nulls, functional dependencies linking uncertain facts, disjunctions requiring at least one unknown and recursive rules do not belong to the exact independent interval fragment. Time, mapping, visibility and consistency checks happen before constructing this fragment. Proof IDs may be versioned even when answer keys are stable.

| TIDE operation | Grounded output key and conjunction | Boundary |
|---|---|---|
| service_owners | owner, any visible assignment of the service | Multiple owners are permitted. Do not assume uniqueness. |
| open_high_priority | source-qualified issue identity, active scope and mapped open and high membership | Preserve unknown status, observed-only records and excluded/positive collisions as admission failures under existing B0. |
| count_open_high_priority | cardinality of the preceding distinct keys | An exact B0 count includes its evidence relation. |
| issue_resolvers | ordered commit and author key supported by issue root, explicit resolution link, matching commit with author and author record | All four atoms for each path. No semantic similarity edges or inferred links. |
| Existence and at-least-k | monotone wrappers over these sets, k a nonnegative integer | Design probes only. No new B0 templates. |

[Temporal binding](../../intelligence/temporal_execution.py#L41), [ownership](../../tide/evaluator.py#L39), [visibility](../../tide/visibility.py), [issue evaluation](../../tide/issue_evaluator.py#L68) and [release](../../intelligence/durable_fresh.py#L153) are normative for the current implementation. TIDE requires completion and specific error handling even where the research abstraction can certify a weaker proposition. Do not map an abstract partial result to exact B0.

## Authorized worlds

A ground atom includes the source occurrence and version needed for its proof. A missing logical tuple may have several source occurrences. Define L as the admitted positive atoms. For an absent candidate x, let closed(x) mean an authoritative negative for that occurrence or at least one applicable complete slice for that precise occurrence with checked nonmembership. Thus

    U = L ∪ {x ∈ D \ L | ¬closed(x)}.
    W(B) = {I | L ⊆ I ⊆ U}.

Distinguish overlapping certificates for the same occurrence (one valid certificate suffices) from multiple potential sources of a logical answer (each route must be ruled out). If an atom loses its last positive support but remains open, its upper bit remains set. A conflicting authoritative negative for a positive is an integrity error before this construction. A statement that a slice is complete does not say that its members are negative.

More generally intersect W with trusted constraints Σ. The canonical exact case assumes L and U themselves are admissible and W nonempty. Intermediate worlds need not be independent for the endpoint argument. If either endpoint violates Σ, retain conservative bounds only after consistency has been established separately. Do not assume deciding general satisfiability is cheap. Some incomplete representations have no common minimum or maximum. This is a restriction on the research theorem.

For a set query Q let S=Q(L), P=Q(U). For every admitted world I,

    S ⊆ Q(I) ⊆ P,    ℓ=|S| ≤ |Q(I)| ≤ |P|=u.

With attainable endpoints these give exact certain and possible sets and tight extrema, though there need not be a world of every intervening size. A public partial certificate may disclose an approved subset of S and safe lower and upper bounds only. P is an internal overapproximation and may contain guesses. Never serve it as factual evidence. Some policies disallow even a range or its width.

| Disposition | Rule for admissible inputs |
|---|---|
| Exact set | S=P, plus all mandatory evidence and release obligations |
| Exact distinct count | ℓ=u, subject to the evidence contract |
| Verified empty | P empty, scoped to the authorized set. A count of zero is an exact scalar. |
| Threshold true / false | ℓ≥k / u<k respectively. Existence uses k=1. A false threshold with k>1 does not imply emptiness. |
| Partial | Nontrivial approved facts or bounds, without an exact answer to the requested projection |
| Unknown | Insufficient certifying information, undecided boolean, unsupported projection, or no authorized partial disclosure |
| Conflict | Inconsistent admitted evidence under the stated constraints. Never use universal truth over an empty world family. |
| Unavailable | Unauthenticated or unavailable authority, untrusted cut, failed validation, stale metadata or missing mandatory resources |

First enforce trusted admission and disclosure. Resolve conflicts only in the admitted projection. A failed integrity proof and a proven contradiction are different. Existing TIDE can map a semantic conflict to insufficient_data, for example conflicting issue classifications. An unavailable authority must not cause a descriptive response about hidden evidence. A complete denied population can yield an empty authorized projection only if that statement itself is permitted.

## Certificate and selective acquisition

The private certificate stores B, query identity, source and derivation IDs, positive support and possible-proof counts, blocker references for every excluded derivation, integrity/admission decisions, sufficient bounds, and a checkpoint for all versioned dependencies. A checker validates trusted base decisions, the completeness of the grounding enumeration including absent matches, derived gate values and release obligations. Storing one missing input per excluded proof is sufficient only if a current audit establishes that every possible proof was enumerated. For all-witness results, track every live path, even when the set or scalar is unchanged. Externalizing a compact digest cannot replace checking completeness.

A paid action a has scope, known positive cost c(a), trusted source, result limits, deadline, eligibility, possible outcomes and dependence structure. It may disclose positives, certified exclusions, a complete slice or no usable evidence. During one immutable cut refine L upwards and U downwards only on validated statements. A bounded API that returns its cap does not prove exhaustion. Changing the cut aborts the decision process. The goal is the least total expected cost of reaching an admissible answer or a bounded safe abstention, subject to the same success constraints for all policies. Avoid the degenerate always-abstain optimum by fixing the exact target, a hard budget and a lexicographic objective of maximizing certified completion then minimizing cost. Unknown probabilities require a separately declared worst-case or empirical objective.

Events include both images of insertion, deletion, effective correction or movement, grant, revoke, policy attribute or group change, coverage grant/withdrawal, lease/time boundary, catalog or mapping replacement, publication and lineage rotation, integrity conflict, stream gap and query change. A new t is a different query coordinate unless explicitly maintained as a moving head. New events cannot retroactively change a trusted pinned t except through an invalidated history contract. Changes to current permission can invalidate even that pinned answer.
