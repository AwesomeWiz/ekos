# M2 · A2 maintenance, sync, temporal graph and operations (Arnold)

| | |
|---|---|
| Builds on | [ledger-store-m1.md](ledger-store-m1.md) (ledger, certified readers) and proposal r1 (`docs/phase 2/TIDE_Storage_Transaction_Proposal_Arnold_r1.md`) |
| Normative | TIDE v1.0 for exact queries; Master Specification v2.0 for R02, R08, R09 and R14 |
| Dependencies | stdlib only. The `neo4j` driver is optional and used only by `python -m tide.cli project` |

## Run

```
cd tide-research
python -m pytest -q tests                                                   # 194 passed, 4 skipped
TIDE_AT01_STORE=at01_store_adapter:real_store python -m pytest -q tests     # 195 passed, 3 skipped
python bench/bench_ledger.py --out bench/results-local.json
python bench/bench_invalidation_precision.py --out bench/results-precision.json
python -m tide.cli {init|verify|backup|restore|project} ...
```

## What is delivered

| Area | Module | Tests |
|---|---|---|
| Change events (C-11) | `tide/events.py` | `test_maintenance_a2.py` |
| A2: apply, gaps, late events, unknown changes, reconcile with deletion discovery, policy epochs, fenced install, reuse, evict, outbox | `tide/maintenance.py`, `tide/dependencies.py`, migration `0002` | `test_maintenance_a2.py` (25) |
| Temporal graph intelligence: reachability and impact with witness paths, Tarjan SCC, ownership gaps, historical diff, incident timeline; experimental degree and personalized PageRank | `tide/graph.py` | `test_graph.py` (12) |
| Outbox to graph projection: reference sink, Neo4j sink, ordered worker, dead letters, rebuild | `tide/projection.py` | `test_projection.py` (11) |
| Connectors: sync runner, retry and backoff, dead letters, webhooks (HMAC and delivery dedupe), permission tracking; Jira, GitHub, SQL and REST adapters | `tide/connectors/`, migration `0003` | `test_connectors.py` (14) |
| Operations: offline verification, online verified backup, restore with a new lineage, CLI, benchmarks | `tide/ops.py`, `tide/cli.py`, `bench/` | `test_ops.py` (4) |

## Correctness rules this milestone enforces

1. **One unit per write.** A unit contains the fact versions, scope and coverage state, invalidations, heads,
   the event record and the outbox message. They commit together or not at all. Fault injection at three stages
   shows a full rollback and a clean replay (`test_a_failure_anywhere_in_the_unit_rolls_everything_back`).
2. **Only reconciliation certifies.** A sequence gap, a late event, an unknown change, an undecodable record or a
   failed listing decertifies the scope until a complete listing succeeds. A failed or partial listing never
   deletes anything.
3. **I1/I4 differential.** 30 seeds × 60 random steps cover upserts, moves, deletes, gaps, late and unknown
   events, reconciliations that discover deletions, and policy changes. Every `READY` entry returned by
   `reusable` equals a fresh B0 evaluation over the same ledger. There are more than 300 non-vacuous reuse
   checks and no mismatches.
4. **The fence is rechecked at install.** Any movement of data, policy, coverage or mapping heads after the read
   makes `install` return `stale`.
5. **Connectors never fabricate effective time.** Jira versions are rebuilt from the changelog, GitHub versions
   from issue events, and authors from the account's `created_at`. Rows that carry only an observation time are
   written as `OBSERVED`. History that cannot be interpreted (a truncated changelog, a `transferred` event) is
   dead-lettered and decertifies the scope.
6. **Webhooks are hints.** After verification and dedupe, the record is re-fetched from the source. A failed
   re-fetch becomes an `unknown_change`, never a guess.
7. **The projection is derived.** It is idempotent under redelivery and ordered: a batch stops at the first
   retryable failure. A dead letter marks the projection degraded until it is rebuilt from the ledger.
   Projection reads carry no coverage and are never exact answers.

## Findings for the team

- **For Alen (C-09, membership guards).** B0 membership admits **OBSERVED** issue rows of the same source
  whatever their project, and they force `insufficient_data`. A guard set of `project_id = P` plus `<unscoped>`
  never sees such a row in another project, so a READY entry stays wrong.
  `test_project_only_guards_miss_an_observed_row_in_another_project` reproduces this. The ledger now exposes the
  metadata key kind `@time_basis`. The guard `(issue, @time_basis, observed)` closes the gap, and the
  differential test passes with it.
- **The counterclaim case raised earlier needs no extra guard.** An EFFECTIVE fact that places an issue of P in Q
  is not a B0 candidate for P (`test_effective_counterclaim_for_another_project_does_not_change_membership`).
- **Scope membership follows the current version.** A fact belongs to the scope whose partition holds its current
  version (open-ended, else the latest `valid_from`). Earlier intervals, such as the time before a project move,
  travel with the fact. For resolver reads, an issue is also certified through the certificate of the partition
  that holds it.
- **For Abhishikth.** The membership reader now selects only B0 candidates: rows in scope, project-less rows and
  OBSERVED rows. AT01 (94 checkpoints) and the differential still pass. Resolver reads are unchanged.

## Cross-check against Alen's independent oracle (`0fb7b36`)

`bench/cross_check_oracle.py` (opt-in, `TIDE_ORACLE_PATH`) exports each committed ledger state as an AT01
packet and evaluates it with the oracle. The oracle is only imported by this script, so its independence
is unaffected. 20 seeds × 80 random steps × 4 membership queries (`bench/results-oracle-crosscheck.json`):

| Check | Result |
|---|---|
| E1: B0 vs oracle on the same ledger state | 6,400 comparisons: 6,260 agree. All 140 disagreements are the P-14 counterclaim (B0 `exact`, oracle `insufficient_data`); no other discrepancy |
| E2: A2 + B0, oracle guards (full / targeted, without the `issue` wildcard) | 0 / 0 missed invalidations (644 / 1,502 reuse checks) |
| E3: A2 + oracle (P-14 interpretation B), targeted guards | **4 missed invalidations**: the counterclaim is invisible to query-only guards |
| E3: A2 + oracle, full guards (with the `issue` wildcard) | 0 missed (644 reuse checks) |
| E3: A2 + oracle, targeted + supplemental `issue_id` guards for the scope's direct rows | 0 missed, with 1,246 reuse checks (about 2× the reuse the wildcard allows) |

TIDE §6.3 forbids deriving the *sole* guard from returned records; supplemental `issue_id` guards next to
the query-derived ones are permitted. If P-14 resolves to interpretation B, the membership reader must also
return EFFECTIVE rows in other projects for issues that have a direct row in the scope.

## C-17 release store (proposed, needs Antony's ratification)

`tide/release.py`, migration `0005`, `tests/test_release.py` (13 tests).

- **`seal`** is one `BEGIN IMMEDIATE` transaction. While writers are excluded it:
  - rechecks the full fence, including lineage;
  - requires the pinned authority's policy epoch to equal the ledger's, so there is one policy publisher;
  - runs the caller's authority decision, which must not do network I/O;
  - stores the exact response bytes under a deterministic `release_id` (fence, authority, request and
    response digests).

  Nothing is sent inside the transaction.
- **`begin_dispatch` → send → `complete_dispatch`.** Before sending, it rechecks lineage, the deadline, the
  ledger policy epoch and the authority, and verifies the bytes against the sealed digest. Any failure durably
  voids the release (`expired | lineage | policy_changed | authority_withdrawn | integrity`).
- **Crash recovery.** Superseded by the closure work ([phase2-closure-arnold.md](phase2-closure-arnold.md) §10): by
  default `recover` voids a release left in `dispatching` (`ambiguous_after_crash`) and a new seal is required;
  `redeliver=True` keeps the same-id resend described here. Expired releases are voided.
- **Data hygiene.** Bytes are purged once a release is dispatched or voided; the digest remains.
- **Restore.** A restore rotates the lineage, so open releases void and old fences can never seal.
- **Projections.** A projection records the lineage it was built from and refuses to run until it is rebuilt
  after a restore.

## Measurements (Windows laptop, Python 3.13, single process; `bench/results-*.json`)

| Measure | Result |
|---|---|
| Apply throughput, `synchronous=FULL` / `NORMAL` | 316 / 394 events/s |
| Certified membership read, 100 / 1,000 / 5,000 facts (p50) | 2.6 / 8.7 / 35 ms (was 8 / 60 / 303 ms before candidate narrowing) |
| Apply latency with 10 / 1,000 / 10,000 installed evidence entries (p50) | 2.3 / 3.3 / 11.9 ms |
| Reads during continuous writes (5 s) | 403 reads at 320 distinct heads; p50 8.5 ms, p95 32 ms. No read ever saw a partial unit. |
| Invalidation, 5 seeds × 150 events: false negatives (T0 / B2-like / B4-like) | **0** / 246 / 0 |
| Invalidation precision (T0 / B4-like) | 0.149 / 0.100. The gain is modest on this 4-entry workload; the OBSERVED guard is relation-wide by design. |

**Decision.** About 400 events/s is roughly 1.4 million events per hour on one node, well above the GitHub and
Jira change rates of the target organisations. Following the brief, no distributed infrastructure or server
ledger is introduced. The trigger to revisit is sustained ingest above roughly 100 events/s per tenant, or a
need for multiple writer processes. Either would require a PostgreSQL ledger with the same unit semantics,
which is not built.

## Not done, blocked or unverified

Updated by the closure work: the current list is [phase2-closure-arnold.md](phase2-closure-arnold.md) §13. The
items below are kept as written at M2, with notes where they have changed.

- **Neo4j and PostgreSQL were not run.** Docker Desktop's daemon was not running and no server was available.
  The Neo4j sink is tested only against a recording driver (statement shape, one transaction per version,
  parameters only). Its Cypher has not run against a live server. No PostgreSQL adapter exists.
  *Closure:* the opt-in `tests/test_projection_neo4j_live.py` has since passed against a throwaway Neo4j 5.26 server.
  PostgreSQL is still not applicable.
- **Live GitHub and Jira APIs were not called.** The adapters are tested against fake transports that follow
  the documented REST shapes. Rate-limit headers, real pagination limits and real webhook header names need a
  sandbox check.
- **Shared contracts still pending:** template registry v1 (partitions are provisional, and resolver-related
  relations are certified relation-wide per GitHub scope), Alen's real C-09 guard generator (tests use a
  stand-in), and Antony's policy semantics (the ledger persists and stamps policy epochs; deny-set semantics in
  the connectors are a placeholder).
- **Coverage certificates are not valid-time qualified.** If a project move was missed, reconciliation of the
  old project can delete the fact's history until the new project's scope re-asserts it. Past-time answers for
  the old project can be wrong in that window. This needs registry v1 or time-qualified certificates.
  *Closure:* certificates are now VT-qualified with a move frontier, and reconciliation classifies vanished facts
  for adapters with `locate` (Jira). Adapters without it keep this limitation.
- **One sync runner per scope** is assumed. Concurrent runners on the same scope are not coordinated.
