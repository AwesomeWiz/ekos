# CB-1 · Does the TIDE speed advantage survive stronger controls?

**Only for part of the workload.** Statistics made TIDE markedly faster than its uninitialized baseline. Direct SQLite over the same ledger delivered a lower median at every scale. DuckDB had the shortest 100K lifecycle. The evidence supports collecting planner statistics and retaining governed proof semantics. It does not support a TIDE-specific speed or novelty claim.

[Explore results offline](explore.html) · [Tables and ranges](TABLES.md) · [Semantics, source revisions and replay](METHOD.md) · [Trial records](trials.csv) · [Component timings](components.csv) · [Other frameworks](NEXT.md) · [Checksums](manifest.sha256)

## Findings at 100K

Medians of three independent database estimates, in ms except lifecycle. Full distributions at all three scales are in TABLES.md.

|Path|Selective|Fanout|Mixed warm|P95|P99|Lifecycle s|
|---|---:|---:|---:|---:|---:|---:|
|Default TIDE|77.23|142.42|80.79|241.98|363.89|30.05|
|Analyzed TIDE|2.56|87.20|2.64|87.75|91.66|22.07|
|Direct SQLite|1.56|5.82|1.64|5.91|7.11|20.47|
|XTDB|80.42|175.06|91.20|319.99|431.43|66.55|
|DuckDB|4.23|7.64|4.30|11.26|13.79|4.75|
|Neo4j adapter|3.99|654.66|4.21|654.98|798.10|165.43|

* Each path completed nine cells, 54 overall. Across the 18 eligible scenarios at each size there were 4,860 correct values and 4,860 complete matching proof multisets on the same calls. All 2,430 observations in the historical subset matched. The 540 withheld calls exercised only controlled missing-coverage and unavailable-authority guards. These figures count repeated executions of 20 scenarios including guards. No blind human test or live authority was involved.
* At 100K B had lower selective latency than D, E and F on these adapters. B and C selective ranges overlapped. The same SQLite plan probe chose ix_fact_versions_known in all nine A cells and ix_fact_versions_k1 in all nine B and nine C cells. The full sample includes the 0.184 s median cost of targeted analysis in B. No credit is assigned to statistics for earlier ingestion. B's 100K peak working set of 145.34 MiB and closed storage of 40.51 MiB were close to C's 145.08 and 40.51. DuckDB used 117.77 and 12.76 respectively.
* Fanout exposed the cost hidden by the median. The hot service has 10, 100 and 1,000 witnesses as the scale increases. B's fanout median grew from 2.38 to 8.21 to 87.20 ms. C went from 1.45 to 2.04 to 5.82 ms. On the 100K ownership-list case alone, B spent a median 66.01 ms decoding facts, 8.43 ms in SQL and fetch, and 9.17 ms in evaluation including 0.91 ms inside the policy callback. Complete response time was 89.86 ms, against C's 5.62 ms. A distinct count still has to return all alternative proofs. Avoid attributing this cost entirely to authorization. The experiment does not establish that skipping typed validation would be safe.
* DuckDB's 100K median bulk and dense times were 2.63 s and 0.35 s. It ingested explicit versions without TIDE's complete ledger invariants. XTDB used official native history with verified transaction cuts. It loaded in 7.44 s and required 12.98 s for the dense correction. Neo4j dense times in seconds were 107.15, 104.78 and 3.17. The variation remains unexplained. JVM startup, query shapes, per-row bridge costs, log durability, memory pressure and cache behavior all constrain interpretation. No ranking of database products in general follows from one replay.
* The workload uses a single source with synthetic authorization, an adapted two-hop join and a daily range. GB-1 labels were retained alongside new backdates and skew. It does not qualify arbitrary timestamp interpolation, multi-source negatives, independent release policy, arbitrary joins or load under competing clients. Three blocks do not support strong inferential claims. Reported first reads occur after ingestion and warm P99 is a sample maximum.

## Direct attribution

[Same-file control](isolate-fresh.json) · [executable](isolate.py) · [superseded cached diagnostic](isolate.json)

The 10K same-start request in a single store took 12.26 ms on the typed path and 11.21 ms on direct SQL before analysis, 3.65 and 2.87 ms after analysis, then 16.07 and 11.22 ms after removing the service index only in that disposable control. The direct plan reverted to known and the typed plan used the primary autoindex. The service index and statistics both matter. The typed path adds work.

Native recompilation of the expanded analyzed point statements took 132.8 µs for the typed reader's SQL and 69.5 µs for direct SQL. Stepping took 41.1 and 22.6 µs respectively before conversion. These are medians of 20 repeats after the first compile. The control retains sorting and full row selection in the application query. C projects only the necessary fields and sorts the output once. The main experiment includes binding, SQL, decoding where applicable, coverage, authorization, witness projection and serialization. Exact component boundaries and nesting are in METHOD.md. The direct path is a narrow experimental control with equivalent eligible outputs on the controlled inputs. It is unsuitable as a replacement for governed execution.

## GB-2 application handover

[Unchanged patch](../gb2/ledger.patch) · [lock probe](locks.py) · [results](locks.json)

**GO for reviewed, explicit maintenance only.** The temporary application copy passed 19 ledger tests. In a separate run an existing BEGIN IMMEDIATE made refresh fail with SQLITE_BUSY after 11.03 s. The competing transaction remained open. Injecting a denial of SQLite ANALYZE raised SQLITE_AUTH. Both failures left the ledger's history, head, lineage and fence unchanged. A pinned WAL reader retained epoch 1 and the old schema view while a worker refreshed statistics and then committed a correction. A new reader and a reopened ledger saw epoch 2 and 1,002 versions with the persisted 1,000-row estimate from the original load. No implicit reanalysis occurred. A reader surviving this sequence does not establish lock-free writes.

Invoke Ledger.refresh_fact_statistics() explicitly after successful representative bulk commits in a scheduled maintenance window, using the existing writer coordination. Record elapsed time, failure class and a representative subsequent plan on a new connection. Defer contention to a later maintenance window. Do not replay committed ingestion on refresh failure. Reassess distribution drift before scheduling further maintenance. Do not attach refresh to startup or requests. No application patch was installed. Coverage, identity, transitive authorization and release contracts remain independent blockers.

## Evidence custody

Raw filenames use arm, initial row count and zero-based block, for example [D-100000-0.json](D-100000-0.json). Each contains event fingerprints, stage times, response digests over complete answers and proofs, proof counts and correctness flags. Independent synthetic labels and full proof lists regenerate via run.suite. The XTDB rows also include transaction markers. Results exclude provider data, databases, runtime archives and weights. The initial XTDB feasibility probe was interrupted by a bounded output pipeline and its disposable directory removed. Only the subsequent complete trials count. A first patch rehearsal omitted the test file and stopped before applying. The corrected rehearsal includes it. The stale EXPLAIN observation is preserved separately.

The application and research heads remain pinned. All 241 earlier research paths were checked against Git. 209 working files matched raw blobs and 32 earlier Zep/NR text files matched after normal Git CRLF conversion. No earlier files were rewritten. Historical verification and AT01 pins passed. No rerun of the full application or Oracle suite is claimed. No new credentials, paid inference, model requests, provider processing, activation, commit, push or merge.
