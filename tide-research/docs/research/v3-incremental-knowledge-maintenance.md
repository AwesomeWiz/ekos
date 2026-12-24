# Maintenance and acquisition measurements

Data in benchmarks/task2/scale-results.json, embedding-results.json and controls-results.json. All data synthetic. Latencies in milliseconds. Wall clock and process CPU are recorded separately. The process CPU clock has coarse granularity on this Windows host. Zero CPU readings on small operations are unresolved samples.

## Heterogeneous proof changes

Dependencies now indexes reverse edges. MaintenanceTurn.refresh compares immutable observations, changed permissions, operator revisions and topology. It computes the transitive affected set, checks all required members, rejects conflicting alternate values and re-evaluates remaining independent proofs. The caller must provide a complete stable policy and freshness predicate and explicitly mark any external implementation revision. A withdrawal retains the vertex as denied. A different vertex set requires rebuilding. Unaffected outputs are request-local only. A discarded turn recovers by full replay.

Three source sizes × two update widths × six events gave 36 selective/full pairs. Source types rotate through temporal, metadata, cell and relationship tags with synthetic integer payloads. Graphs include a shared input and an alternative proof. Changes cover correction, withdrawal, restoration, publication, operator notification and source revision. Every selected answer and witness equaled full recomputation. Zero differing outputs fell outside the dirty set. Conservative rechecks where the value and witnesses stayed equal are counted separately in each row. Shared dependencies can amplify a small input update.

| Leaves | Width | Reverse links | Full mean | Selective mean | Initial peak Python bytes |
|---:|---:|---:|---:|---:|---:|
|16|1|28|0.357|0.265|21328|
|16|8|28|0.361|0.389|16192|
|64|1|112|1.239|0.733|60328|
|64|8|112|1.118|0.905|58736|
|160|1|280|3.966|1.905|137776|
|160|8|280|3.329|2.254|137776|

At 160 leaves a single change touched three results. A batch of eight typically touched 44 including shared effects. The 16-leaf wide case favored full evaluation. Both methods rebuild the reverse structure and check current eligibility, so this does not establish sublinear end-to-end maintenance. Operator notifications exercise invalidation, not a deployed compiler upgrade. No persistent cache, installation, recovery journal, A3 or A4 admission.

Separate real TIDE A2 controls used the existing temporary SQLite World harness to apply 16, 64 and 160 issues, withdraw one and recompute fresh counts. Counts changed to 15, 63 and 159. At 160 the withdrawal took 3.77 ms and fresh recomputation 42.06 ms. Storage and policy semantics differ from the in-memory experiment. No cross-engine speed ratio is valid.

## Eligible candidate acquisition

EligibleIndex builds exact typed alias postings only after eligibility and complete partition count checks. The source, projection and resource tuple groups every observation, including observations under other titles. Repository filters precede binding. The original resolver still decides matches. An incomplete posting exceeds the candidate budget and fails closed. A generation change fences further queries. A fresh index rebuild is the update path. The native adapter uses this for large exact lookups only. It bounds its fixture snapshot at 4,096 items. The 100,000-row result is a standalone research measurement.

Five questions per size include two aliases colliding across distant records, a qualified scope, a missing subject and direct name and alias lookups. A synthetic excluded row is filtered upstream. Scores check resolution state, not identity accuracy on arbitrary natural language. The fixed ranker uses title and text. Explicit aliases favor the index. Semantic and hybrid controls also received aliases. Stage budgets compare at most three downstream observations. Lexical ranking and the index build still see the full eligible partition.

| Rows | Full mean | Lexical top 3 mean | Indexed mean | Progressive 1→3 mean | Build with tracing | Rebuild without tracing | Peak bytes |
|---:|---:|---:|---:|---:|---:|---:|---:|
|100|1.475|1.036|0.140|0.084|21.85|5.13|131968|
|1000|11.124|7.471|0.144|0.091|217.51|54.68|1200915|
|10000|162.669|93.901|0.175|0.085|2594.22|754.79|11593922|
|100000|1017.044|631.074|0.148|0.080|25758.55|6462.41|121837761|

Full, indexed and progressive matched 20/20 states each. Fixed lexical matched 16/20. Across five questions at each size the full resolver examined 5N rows, lexical passed 15 after full ranking, and indexed and progressive passed six each. This count excludes failed initial budget checks and index construction. All timings use a single fixed ordering and small samples. Indexed cold execution can be much slower than scanning. No cross-request index has been enabled.

Actual normalized BGE base en v1.5 CPU embeddings on the 100-row slice matched 5/5 states, reciprocal-rank hybrid 4/5. One 105-input batch took 5.52 s. No character proxy or extrapolated embedding performance at larger sizes. This is a small measured sample, not a calibrated optimizer training set.
