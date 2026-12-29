# GB-2 replay and scope

GB-1 was frozen at 3a6a877f20b5ceac4e8be713d0e3036aae29e84d on research base a2535e4e18c0c251f2651a62499ced581d8dfd81. Use the [GB-1 runtime and import paths](../gb1/REPLAY.md) with a clean application checkout at d48e4a3028c49d52b6aedef42f987120929e05a9 and Graphiti v1.0.1 at 946db6bd543ae45aa657bf855afd8d8a64ef1e16. Use git -c core.autocrlf=false when checking out to preserve mixed raw file endings. Read the frozen evidence offline from this directory with assertions enabled.

~~~powershell
python -B ../gb1/verify.py
python -B summarize.py
python -B ../zep-review/verify.py
~~~

To rerun with the GB-1 interpreter and environment, set GB_SCRATCH to an existing disposable local directory. Run check_patch.py with both the application research and tests folders on PYTHONPATH. It imports the application tide package, applies ledger.patch to a temporary copy only and runs the ledger tests. For new measurements run these scripts from a fresh empty output directory. The example assumes the initial shell is here.

~~~powershell
python -B check_patch.py
$bench = (Get-Location).Path
$out = New-Item -ItemType Directory -Path (Join-Path $env:GB_SCRATCH ([guid]::NewGuid().ToString()))
Push-Location $out.FullName
try {
    foreach ($script in 'repeat.py','maintenance.py','drift.py') {
        python -B (Join-Path $bench $script)
        if ($LASTEXITCODE) { throw $script }
    }
} finally { Pop-Location }
~~~

For a new summary, copy summarize.py into a separate gb2 folder beside an unchanged gb1 folder, place the new raw JSON in that gb2 folder and use python -B summarize.py --emit. The sealed manifest applies only to the recorded run.

## Comparison design

* Serial, independent processes and new databases. At each scale the first block runs graph, tide, stats. The second reverses that order. This balances early and late positions but keeps default SQLite in the middle. Two runs per arm show variability without establishing population confidence intervals. An early harness attempt failed before ingestion because the wrapper required an omitted optional argument. No timings or answers from it entered the data.
* graph uses embedded Neo4j with Graphiti date filters on supplied version images. tide and stats use the same SQLite ledger, snapshot reader and evaluator. stats adds full ANALYZE after all updates. All arms commit each of the six batches atomically, close the store and measure remaining files. SQLite uses WAL and FULL synchronous. Neo4j uses its embedded transaction log defaults. Commit semantics, connection reuse, checkpoints and physical durability costs differ. No raw Graphiti ingestion, LLM, provider or live release is compared.
* One first pass and five rotating warm passes. Each pass has 13 eligible queries and two harness-level withholds. Compare values and sorted proof multisets including versions, resource IDs and distinct alternatives against GB-1 labels. Withholds never enter query percentiles. Two-hop requests include dependent calls. Each database contributes 65 warm measurements. P95 is nearest rank. Ranges span per-database values. These are repeated synthetic requests, not independent evaluation labels.
* Lifecycle measures wall time inside GB-1 main from engine initialization through close. Includes schema, workload construction, hashing, writes, statistics with before/after plans, first pass, warm queries, gates, verification, final plan diagnostics and shutdown. Excludes interpreter launch, temporary directory setup, post-close sizing, results serialization and cleanup. Startup includes schema in the combined column. CPU is process time. Peak is the Windows process peak working set through shutdown including interpreter, generated objects, in-process JVM and resident mappings. It excludes other processes and is neither dedicated engine memory nor total host cache. Closed logical bytes include surviving store files and logs, excluding transient WAL peaks. Neo4j heap cap 1 GiB and page cache 96 MiB. Background activity, including local patch testing during the first 100K graph block, was uncontrolled. With 934,268,928 bytes of physical memory available at preflight on an approximately 8 GB machine and a prior 100K graph peak above 1.5 GB, the larger trials were declined despite 138.75 GB disk free.
* Read diagnostic rows for EXPLAIN on the last captured Cypher query and a representative SQLite payments lookup. SQLite probes trace the actual reader SQL. The maintenance timings bracket the SQL statement and fetch on an already opened connection. Probe reads and backups are diagnostic work outside the comparative lifecycle. Progress callbacks count blocks of VM instructions, not rows or exact planner costs. sqlite_stat1 gives average prefix cardinalities. EXPLAIN QUERY PLAN on this build does not report numeric internal cost estimates.
* The maintenance trace starts with empty-store commands, tests three alternatives on separate backup copies after bulk load, then follows the original store with targeted statistics across changes. Its initial lookup uses epoch 1 until epoch 4, then uses epoch 4 to keep the historical answer fixed even after updates. The skew step appends as many hot-service versions as the entire ledger already holds. It checks current hot cardinality separately. drift.py tests a second direction of distribution change with a current lookup. Neither test certifies other templates, cross-source coverage, cross-instance identity, concurrency, hot-key latency or production release.
