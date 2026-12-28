# NR1 · Should TIDE pursue Dual-Frontier Certificate Repair?

**N1 — engineering integration only. NO-GO for an original algorithm claim.** 28 December 2026. AEKOS research baseline `e11c2dc7d1f09d222a80a94b78f0b65aa1b89e7b`. This is an isolated design review, with no product or frozen benchmark changes.

For the tractable fragment, the two proposed frontiers are the outputs of a positive query over the lower and upper authorized databases. A proof is a conjunction, alternative proofs are a disjunction and an exclusion is a blocked derivation or complete slice. Maintain missing-input counts for each proof and live-proof counts for each distinct key. This is existing counting maintenance with two valuations. It handles pure coverage and pure permission events when those are ordinary inputs. A baseline can use exactly the same work lists, reverse indexes, thresholds and evidence links. The maintenance kernel itself therefore reaches the N0 rejection condition.

The full service also requires an independent trusted observation contract, priced evidence, disclosure rules and a dispatch barrier. We did not identify a single published system with every guarantee and identical end-to-end cost. This does not justify a new algorithm. The overall recommendation is N1 because combining existing mechanisms into a testable contract is the surviving contribution. No N2 or N3 mechanism is advanced.

## Review path

| Document | Decision it supports |
|---|---|
| [Literature and closest-prior-art matrix](literature.md) | Which mechanisms already exist, and where each comparison stops |
| [Search log](search-log.md) and [source manifest](sources.json) | Queries, citation paths, research limitations, versions, content hashes and patent screening |
| [Formal semantics](semantics.md) | Exact tractable domain and authorized answer types |
| [Constructive reduction and pseudocode](reduction.md) | Equivalent relational baseline, repair, release and acquisition |
| [Proof attempts and counterexamples](proofs.md) | Conditional guarantees, complexity, impossibility and cost limits |
| [Independent evaluation plan](evaluation.md) | Strong comparators, external data, adversarial cases and stop rules |

## Why the verdict changed

The prior Zep review had already eliminated broad claims around bitemporal memory. PAGR section 18 goes further by describing evidence withdrawal, surviving monomials and reconsideration via provenance. AU-DBs already reason about bounds under uncertainty. Partial completeness patterns already localize certified regions. DBSP and Differential Dataflow admit those inputs as changing relations. Precomputed permissions have operational precedent. A receipt can establish admissibility relative to a commitment without proving that no relevant alternative was omitted.

A concrete example makes the overlap clear. Two independent publishers can supply a record for the same owner. When both are certified empty, the owner's membership interval is [0,0]. If one publisher withdraws completeness with no row changes, it becomes [0,1]. A qualifying record makes it [1,1]. Revoking its source while a second source remains unresolved changes the interval again. Each change is a zero crossing in an ordinary indexed view. Only an authorized disclosure policy can decide whether to expose that interval.

## Small reasoning check

A throwaway exhaustive calculation tested a finite Boolean example, without adding runnable code to the package. For inputs a,b,c use outputs y=(a∧b)∨c and z=b∧c. Each input is absent, unresolved or certain. For each of the 27 states, enumerate all choices of unresolved bits and compute the intersection and union of results. For each ordered pair of states, initialize missing counts on the first state, apply the old-minus-new bit delta on each proof and compare live keys against the enumerated second state. Both planes matched on all 729 transitions, including no-ops. This is an arithmetic sanity check, not a general proof, speed benchmark or independent evaluation. It excludes policy, transactions and disclosure.

## What could still justify research

A narrower open question for this project is whether a retained, factorized proof index can lower **paid acquisitions** across repeated publication and authority changes under a precise issuer model. Fix overlap structure, dependencies between API outcomes, expiration, budget, complete-source obligations and disclosure constraints. Compare with an equally informed incremental engine plus the same optimal or competitive decision policy. First show that the proposed representation reduces a cost the baseline cannot also eliminate. Otherwise stop. Reusing the label, assuming independent tests or excluding verification work does not satisfy that condition.

**Suggested contribution statement.** We specify and propose to evaluate a governed query-maintenance contract under independent changes to evidence, authority and source completeness. We separate the cost of maintaining derived facts from the cost of acquiring and validating enough evidence to release a result. For a bounded positive fragment we reduce certificate repair to indexed incremental views and identify failures of stronger claims under correlation, missing change events and proof expansion.

This statement makes no worldwide originality, patentability, performance, production authorization or independent qualification claim. The published FR1/G1 measurements do not evaluate NR1. Keep the existing B0 admission and release rules unchanged. No V4, guarded reuse, production A1 or A4 activation.
