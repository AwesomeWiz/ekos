# CB-1 · Replay and interpretation

## Inputs

* Research base 2ab59827a73bd6c5f1b483d39c091380af11433d. See [FR1](../final-research/README.md) for the observation-time ablation and cold/dense counterexamples, [G1](../final-research/gap/README.md) for matched evidence and independent review, [GB-1](../gb1/README.md) for the structured scoreboard and [GB-2](../gb2/README.md) for SQLite plan sensitivity. None of the older timings enters this sample.
* Application d48e4a3028c49d52b6aedef42f987120929e05a9. Import from its tide-research directory. No modified source required. GB-1 supplies events, expectations, adapters, timers and working-set measurement. GB-2 supplies the patch under test.
* Windows, CPython 3.12.14, SQLite 3.53.1 (bundled DLL), JPype 1.8.1, Zulu 25.0.5.1. Use [GB-1's pinned local setup](../gb1/REPLAY.md) with [Graphiti v1.0.1](https://github.com/getzep/graphiti/tree/946db6bd543ae45aa657bf855afd8d8a64ef1e16) first on the import path. F reuses the embedded Neo4j 2026.11.0 library set from the existing Desktop cache and its DatabaseManagementServiceBuilder. This is the GB-2 comparator with Graphiti date filters. No redistribution of Neo4j, no enterprise server deployment and no native Graphiti ingestion in this study.
* [DuckDB v2.0.1](https://github.com/duckdb/duckdb/tree/8d78114e90a53823803660bf821f6073ac87da8c) and [Python wheel source](https://github.com/duckdb/duckdb-python/tree/de8eed775826e6c515af3656a6a88e00559a903b). PRAGMA version returned v2.0.1, 8d78114e90. MIT. The [Python installation guide](https://duckdb.org/docs/current/guides/python/install) and actual stable PyPI and GitHub release metadata were checked before installation.
* [XTDB 2.2.1](https://github.com/xtdb/xtdb/tree/73ec0f016574b76601fdd07b0ddf5f8cb8657e08), MPL-2.0. Official [standalone build](https://github.com/xtdb/xtdb/blob/73ec0f016574b76601fdd07b0ddf5f8cb8657e08/docker/standalone/build.gradle.kts) extracted from the public GHCR image. Linux amd64 manifest 2cc5f93c4e79b241e1a38b77c0506e1de4e5e2f173e5ff247915a00df0349687, layer eab0ec537fb8e3215e427f7ca5611623d7dcea01431ac21bc5dce73dc89cdfba, Java archive cd07ac2523918510196a3881a32b2b7cc84b5c2be1b47a15836432dfcded28ab (all SHA-256). The archive runs in-process on the existing Windows Java runtime via xtdb.node/start-node and xtdb.api/execute-tx and q. No container or separate server process. The native node starts ephemeral endpoints during its lifetime. No external clients. A PostgreSQL client was provisioned during feasibility checks but was unnecessary for execution.

## Replay

Use a new output directory. Set PYTHONPATH as in GB-1 including the pinned application, Graphiti, dependencies and an isolated cbdeps directory. Set NEO_CACHE to the existing Neo4j library and Zulu runtime cache. Set GB_SCRATCH to a local disposable directory outside the repository. Keep Graphiti telemetry off and HF_HUB_OFFLINE and TRANSFORMERS_OFFLINE enabled. The sample below assumes python resolves to the pinned interpreter. Acquire the official dependencies once. No model or external corpus is needed.

~~~powershell
$cb = (Resolve-Path tide-research/benchmarks/cb1).Path
$deps = Join-Path $env:GB_SCRATCH cbdeps
python -m pip install --only-binary=:all: --target $deps duckdb==2.0.1
$env:PYTHONPATH = "$deps;$env:PYTHONPATH"
python -B "$cb/fetch_xt.py"
$out = New-Item -ItemType Directory -Path (Join-Path $env:GB_SCRATCH ([guid]::NewGuid().ToString()))
Push-Location $out.FullName
try {
    foreach ($file in 'run.py','locks.py','isolate.py') {
        python -B (Join-Path $cb $file)
        if ($LASTEXITCODE) {throw $file}
    }
} finally {Pop-Location}
~~~

For new results use a separate copy of the research tree with a clean cb1 containing the scripts and raw files. Keep gb1 and gb2 adjacent. Run python -B report.py --create, python -B tables.py --create and python -B chart.py --create there. Existing trial names are skipped by the driver. Never mix different revisions. To verify these recorded results offline, run the following in the published-layout cb1 directory with the GB-1 Python runtime. No JVM startup is needed for verification.

~~~powershell
python -B report.py
python -B tables.py
python -B chart.py
python -B ../gb1/verify.py
python -B ../gb2/summarize.py
python -B ../zep-review/verify.py
~~~

Run python -B ../gb2/check_patch.py and python -B locks.py from a fresh output location with paths adjusted for a patch replay. locks.py creates its own private copy. The frozen patch touches the ledger and ledger tests only. All performance paths use the original application.

## Equivalence

|Requirement|A/B TIDE and C SQLite|D XTDB|E DuckDB|F Neo4j|
|---|---|---|---|---|
|Effective day|UTC midnight microseconds, half-open intervals|FOR VALID_TIME AS OF, native periods|Integer half-open days|Native date predicates from Graphiti|
|As known at observation epoch|Ledger transaction interval|FOR SYSTEM_TIME AS OF verified transaction time|Integer born/gone interval|Supplied created/expired interval|
|Replacement|Close prior version, append next|DELETE FOR ALL VALID_TIME then insert in same transaction|Close and insert in transaction|Expire prior relationship, create next|
|Ownership proof|Typed facts for A/B, projected columns for C|Document ID and explicit revision, resource|Versioned rows|Versioned relationships|
|Eligibility|Common gate plus actual certificate, ledger head and read fence. A/B call fresh evaluate.|Common gate and synthetic resource filter|Common gate and synthetic resource filter|Common gate and resource predicate in Cypher|
|Joins and range|Repeated lookups|Repeated lookups|Repeated lookups|Repeated lookups|

All eight event batches are fingerprinted. The original 13 eligible GB-1 cases and two guard cases are retained. The load now groups 1% of unrelated versions under hot, with 89 repeating owner names. Sparse updates touch 0.1%, dense updates 10%. Two extra backdates give fact c four revisions and move its valid start from day 10 to day 8. Expectations for these variants were defined separately from database results. Neither the new workload nor the inherited cases are blind independent tests. The range is an exact daily grid over [9,12) at epoch 2. The join is the original bounded two-hop ownership traversal. No continuous interval result or native join optimizer claim. Exact counts and thresholds keep the complete proof multiset. F uses Cypher DISTINCT aggregation, others reduce the returned rows. The proof tuple is owner, fact ID, fact revision, resource and source revision. Resource equals source ID and source version equals revision by construction. Every database is dedicated to the one controlled tenant and source.

XTDB [system time and valid time](https://docs.xtdb.com/concepts/key-concepts.html) have distinct meanings. The synthetic observation clock here is an ordered sequence of complete commits. Each D transaction also inserts a unique ticks row. The harness compares the returned transaction instant to that row's actual _system_from and requires eight strictly increasing instants before reading history. The stored mapping is run-specific. This establishes equivalence at the eight committed cuts only. No equivalence is asserted for wall-clock ingestion delays, multiple independent sources or facts marked TimeBasis.OBSERVED. All ownership facts use EFFECTIVE, since the application evaluator refuses observed-only ownership. C therefore projects only effective rows. No real policy service or release path is exercised.

## Accounting

Three separate block orders are EBACFD, DFACBE and CDEBFA at each scale. E and B of the first block were launched individually, followed by the same serial driver. Each cell uses an independent process and file store. Query order rotates once per pass. The historical subset is initial, before_boundary, at_boundary, alternative, same_start, sparse_update, dense_update, revision7 and revision8. These nine probes include the final state as a reconstruction endpoint. The first request is the first point read after loading, including any deferred imports. No OS cache reset. D verifies its transaction map first. One first pass followed by four warm passes gives 72 eligible warm observations per database, including eight high-fanout ones. Each pass also contains two separate withholds. Serial throughput is queries divided by the sum of measured response durations, excluding pacing and verification. Nearest-rank P99 on 72 samples equals the maximum. Minima and maxima across three trial estimates describe variability, without confidence claims.

Each event uses one logical transaction. SQLite has WAL and FULL synchronous, with ordinary Ledger commits shared by A/B/C. B/C run ANALYZE fact_versions after all writes. C includes the common writer cost. E uses file-backed DuckDB, primary and service indexes, explicit transactions and ANALYZE. E/F split writes into at most 4,096 input rows per statement within a transaction. D batches parameter vectors into a single transaction per event, waits for indexing and uses local log and buffer storage. F uses embedded transactions, two uniqueness constraints and an index wait. Durability, asynchronous checkpointing, recovery guarantees and compression are not identical. Schema is timed separately for E/F, inside startup for A/B/C and implicit for D. Index maintenance is inside write costs. No statistics time is credited against earlier writes.

Life starts before engine creation and ends after shutdown. It includes event generation, hashing, startup, transactions, stats, mapping checks, reads, grading, diagnostics and close. Excludes Python interpreter startup, constructing expected answers, final file sizing, result writing and cleanup. Wall time and process CPU include the embedded JVM where applicable. Windows peak working set includes Python, engine, workload and resident mappings through shutdown. Disk is the total logical size of retained temporary files immediately after close, including D's tiny YAML file. No transient peak or OS-wide cache accounting. XTDB heap 768 MiB, direct memory cap 384 MiB, two active JVM processors. DuckDB two threads and 384 MB buffer budget. Neo4j GB-2 settings use 1 GiB max heap and 96 MiB page cache. CPU affinity and external machine load were uncontrolled. Some diagnostics and development ran concurrently with early trials. With 1,307,004,928 bytes available physical RAM at preflight and 138,751,483,904 bytes free disk, larger workloads were declined given the prior 100K graph peak.

The component timer wraps the application read view in the benchmark process only. The actual reader, decode, certificate, evaluator and policy callback run. SQL spans prepare, execute and fetch. Binding constructs the typed request or parameter tuple. Decode starts after fetch. Evaluation includes policy checks and native witness creation. Proof measures output projection. Serializer emits the complete canonicalized response. Policy timing is per callback in A/B, batched in C/D/E, and included in Cypher for F. Timer overhead is visible especially on fanout. Common admission is timed separately on all six. Missing component measurements are blank. Nested medians must not be added together. The shared SQLite plan field probes the TIDE query shape on all three ledgers. For C's exact SQL plan consult isolate-fresh.json.

The separate 10K attribution run alternates the two readers on one physical ledger. It traces the actual SQL for each, compiles the expanded statement with sqlite3_prepare_v2 and steps it with sqlite3_step on a separate read-only handle in the same DLL. First sample plus 20 repeats. Native steps exclude row conversion and include the language boundary per step. This is a separate diagnostic, not a subtraction from request times. Only the disposable control drops the service index after the statistics condition. The original isolate.json reused a diagnostic connection whose statement cache still reported the removed index. Discard its plans. isolate-fresh.json uses a fresh connection for every plan. The statistics intervention and index deletion were sequential, with possible cache effects. The main paired trials do not drop or force indexes.
