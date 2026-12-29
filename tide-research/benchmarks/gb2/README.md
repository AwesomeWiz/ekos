# GB-2 · Qualifying the SQLite service lookup

**Decision** — submit [the opt-in maintenance patch](ledger.patch) for integration review. Keep deployment disabled. Collect statistics once after a representative committed bulk load. Check again after a material shift in key distribution or a measured plan regression. No forced index, schema change, automatic scheduling or per-request maintenance.

[Method and replay](METHOD.md) · [All 18 runs](summary.csv) · [100K maintenance](maintenance-100000.json) · [Distribution reversal](drift.json) · [GB-1](../gb1/README.md)

## Diagnosis

At application d48e4a3, tide-research/tide/store.py ReadView.versions (lines 213–220) combines equality on tenant, relation and k1 with a transaction range, validity filters and ordered history. migrations/ledger/0001_ledger_core.sql supplies both candidate indexes. Ledger opens a new connection for each read. Empty-store maintenance produced no fact statistics. SQLite 3.53.1 then consistently picked the following access path.

~~~text
SEARCH fact_versions USING INDEX ix_fact_versions_known (tenant=? AND tx_from<?)
USE TEMP B-TREE FOR LAST 2 TERMS OF ORDER BY
~~~

At 100K after updates there were 110,104 versions in one tenant and relation. Epoch 4 admitted 100,004 by start alone, against five payments versions before temporal filtering. For the bulk-only epoch 1 probe the engine executed about 1.5 million VM instructions. With statistics it used fewer than 1,000. The ordering step remained.

~~~text
SEARCH fact_versions USING INDEX ix_fact_versions_k1 (tenant=? AND relation=? AND k1=?)
USE TEMP B-TREE FOR LAST 2 TERMS OF ORDER BY
~~~

After full analysis sqlite_stat1 for known was 110104 110104 18351 12234 versus 110104 110104 110104 2 for k1. The latter estimates two rows on average for a complete equality prefix. The former estimates 18,351 per equal tenant and start epoch, with many starts eligible for the range. This explains the observed sensitivity to missing selectivity information. No change to temporal predicates or proof rules was necessary. The captured Cypher plans use NodeUniqueIndexSeek and expansion.

## Matched structured comparison

Ranges over two databases per cell. All 1,404 eligible answers and full ordered-for-comparison proof multisets matched, 468 per arm. Another 216 missing-coverage or unavailable-authority requests were withheld by the harness. These test the harness boundary only. No genuine authorization certification follows.

|Initial rows|Arm|Warm median ms|Warm p95 ms|Lifecycle s|Peak working set MiB|
|---:|---|---:|---:|---:|---:|
|1K|Neo4j adapter|4.98–6.08|18.19–18.95|29.51–33.44|573–585|
|1K|Default TIDE|2.68–2.83|7.77–7.94|0.80–1.15|25.8–26.1|
|1K|Analyzed TIDE|2.15–2.26|6.13–6.22|0.68–0.72|25.8–25.9|
|10K|Neo4j adapter|4.61–7.65|12.33–20.10|38.88–42.47|643–657|
|10K|Default TIDE|14.83–15.38|42.25–44.83|4.31–4.76|37.5|
|10K|Analyzed TIDE|2.18–2.30|5.61–7.40|2.85–3.07|37.2–37.4|
|100K|Neo4j adapter|4.75–5.09|11.82–12.01|62.05–63.40|1,393–1,482|
|100K|Default TIDE|100.74–107.98|295.66–314.84|39.65–41.04|145–147|
|100K|Analyzed TIDE|2.26–2.49|5.71–7.01|29.84–32.75|144–145.5|

At 100K startup including schema cost 21.49–29.46 s for the graph adapter and 0.16–0.23 s for SQLite. Closed sizes were about 103.24 and 40.50 MiB respectively. Bulk load took 21.13–24.90 s on Neo4j and 24.75–27.81 s across SQLite trials. Updates took 6.48–11.44 and 2.75–3.52 s. Statistics followed all writes. Earlier write differences cannot be credited to statistics. The lifecycle already charges full ANALYZE with plan checks at 24–26, 56–58 and 382–400 ms respectively. Cross-engine differences include the JVM, caches, startup, engine and adapter behavior. Only the within-SQLite comparison isolates the planning intervention by design. These data establish neither an algorithmic resource advantage nor native Graphiti ingestion performance.

## Maintenance decision

Single statement measurements in ms on each disposable scale, separate from the full comparative runs.

|Initial rows|Plain optimize|Optimize 0x10002|Full ANALYZE|Targeted initial|Targeted after dense and restart|Targeted after doubling|
|---:|---:|---:|---:|---:|---:|---:|
|1K|5.05|4.13|7.02|3.08|4.14|4.19|
|10K|9.47|17.89|18.89|17.18|21.37|37.51|
|100K|33.42|204.17|210.95|185.42|196.95|441.52|

Every bulk alternative selected k1. Plain PRAGMA optimize was inexpensive at 100K but returned 100000 2001 2001 1 for k1 despite a single tenant and relation. Targeted ANALYZE fact_versions produced 100000 100000 100000 1. The latter retained the point plan through correction, alternative evidence, same-start replacement, 0.1% and 10% updates and reopening. The post-dense optimize call did not refresh those statistics. No periodic refresh was required on this sequence. One 10K same-start probe still had a 13.71 ms warm median. Doubling volume with one hot key left the selective payments plan intact. The hot query returned 110,104 rows at the largest scale. Low point-query latency cannot be extrapolated to this fanout.

In a separate 10K single-key load, followed by 10K new distinct keys, stale statistics selected the primary autoindex, with a warm median of 23.05 ms. PRAGMA optimize=0x10002 retained it at 23.36 ms. Explicit targeted refresh cost 31.40 ms, changed the mean from 10,000 to two per key and restored k1 at 2.54 ms. No universal refresh interval follows. Budget every explicit invocation, including the SQLite writer lock and connection setup. The three deliberate targeted operations on the largest trace cost about 824 ms in SQL alone. They were diagnostic alternatives to the single full analysis in the comparison.

## Handover

Run the [temporary patch check](check_patch.py) before applying with git apply from the integration repository root. The new Ledger.refresh_fact_statistics() is an explicit maintenance call on the writer side after commit, outside requests. Schedule only in a maintenance window. Report failures separately from ingestion and recheck representative plans on new connections. There is no automatic caller. The disposable patched suite passed 19 tests including reopening, isolation and incomplete coverage. The plan assertion is a performance sentinel for this distribution and SQLite build. Requalify other SQLite versions and templates before rollout. An initial maintenance diagnostic used the wrong sqlite_schema column and aborted before loading. The empty temporary ledger was removed and all measurements use the corrected script.

Only benchmark artifacts and a reviewable patch are published. No active application change, forced plan, authorization change, production use, external data or model dispatch. Q-C1, C-02 and other shared contracts remain outside this qualification.
