# FI-1 corrective: Q-C1 source-qualified coverage and C-02 cross-instance identity

Arnold, 30 December 2026. Branch `feature/arnold-final-integration`, based on Abhishikth's productization publication `b588b68b3618c3c247ad9506e3a5b631cc409411`.

This is an implementation proposal with regression evidence. It is **not** a team approval of Q-C1, C-02, K-1 or S-1.

- **Q-C1 and C-02** still need ratification by Abhishikth and Antony, under the joint approval rows in `docs/research/v3-final-integration-handover.md`.
- **Production A1, guarded A3 and A4** stay disabled. Nothing here touches the independent Oracle, the frozen AT01 fixtures, the four provisional C-09 guards, P-14 or P-17.

## 1. What was wrong (FI-1 audit, characterized at d23e97a)

| Defect | Where | Effect |
|---|---|---|
| Q-C1: tenant-wide wildcard inference | `ReadView._certificate_rows` read `partition_key IN (key, '*')` for the whole tenant, ignoring `source_instance` | A complete `ownership/*` certificate of instance B certified a key that instance A publishes but never certified. B0 answered **exact empty**. |
| C-02: partition identity | `scope_partitions` primary key was `(tenant, relation, partition_key)` | A second instance's `<unscoped>` partition, or an identical native key, could not be registered. Two GitHub repositories could not both own the `*` relations, so only one repository per tenant was possible. |
| C-02: certificate supersession | `Ledger._write_coverage` closed the open certificate of the key tenant-wide | One instance's certificate closed another instance's certificate of an identical key. |
| C-02: fact identity across instances | `fact_id` was tenant-scoped only | A second instance reusing a fact id superseded the first instance's version. The ledger recorded this as a cross-scope move. |
| C-02: reconciliation reach | `Maintenance.reconcile` and `ConnectorRunner._held` treated every tenant fact matching the scope's partitions as the scope's own | A `*` reconciliation of one instance could close another instance's facts. |

## 2. The rule now implemented

All of it is in one pure function, `tide.store.required_partitions`, and its checks `certificates_for` and `proven`. `ReadView.certify`, `certified`, `certification`, `frontier` and `fresh_through`, and `TemporalGraph.certified`, all call this function, so the reader and the graph cannot diverge.

1. **Partition identity** is `(tenant, source_instance, scope_id, relation, partition_key)`. The keys `*` and `<unscoped>` exist only within one scope.
2. **Publishers** are the instances with a partition of the relation registered by the known epoch.
3. **Required instances**:
   - **Unqualified key** (a registry id, `*` or `<unscoped>`): every publisher.
   - **Source-qualified key** (a token starting with `<registered instance>:`): that instance.
   - In both cases, every instance with a partition able to hold the key, because its facts are read too.
   - **Caller-qualified** (`sources=`): the named instances, plus the instances able to hold the key.
4. **Proof per instance**: a required instance with no partition able to hold the key is `unregistered`, so the requirement can't be proven. Otherwise its whole move frontier for the relation is required. Each partition must be proven by **its own scope's** certificates: at least one visible, every one complete, every one covering the valid instant.
5. **Direct claims** (restore or fixture load, `source_instance IS NULL`) are required whenever they are visible on the key or on `*`. With no publishers at all, behaviour is exactly as before.
6. **Absence** is never inferred from silence. One unproven requirement withholds the answer (`insufficient_data`), and that applies to positive answers too.
7. **Fact ownership** (C-02): the new `fact_owners` table records the instance that first wrote each connector fact id.
   - Another instance writing the same id is refused with `LedgerIntegrityError`, even with identical bytes.
   - Reconciliation and vanished-record detection skip facts owned by other instances.
   - Restore and fixture facts have no owner until a connector writes them.
8. **Over-approximation, not under-approximation**: maintained reads and invalidation (`coverage_dependencies`, `predicate_guards`) still match by key. That can over-invalidate, never under-invalidate. Revalidation goes through the corrected `ReadView.certify`.

`Certification` gains `required` and `unproven`, each a `RequiredPartition(source_instance, scope_id, relation, partition_key, role)`. Existing fields keep their meaning.

## 3. Migration `0009_source_qualified_partitions.sql`

The migration is additive and lossless:

- It rebuilds `scope_partitions` with the five-column key, keeping every pre-0009 row.
- It adds indexes for scope-qualified certificate reads.
- It adds `fact_owners`, backfilled only where a fact was observed from exactly one instance (0008 `source_observations`).

`test_0009_rebuild_is_lossless_on_a_pre_0009_ledger` proves the upgrade path.

## 4. Corrective regression evidence

| Test | Before | Now |
|---|---|---|
| `test_coverage_registry::test_ledger_registers_a_second_instances_unscoped_partition_independently` | Characterization: `LedgerIntegrityError` | Registers. jira:demo's certificate doesn't prove jira:other's partition. Positive control after reconciliation. |
| `test_coverage_registry::test_one_instances_relation_wide_certificate_no_longer_certifies_another_instances_key` | Characterization: exact empty | `insufficient_data`. Unproven: `("sql:owners", "unregistered")`. Qualified to the holding instance, it certifies. |
| `test_multi_source_temporal::test_a_new_version_under_a_colliding_fact_id_is_refused_across_instances` | Characterization: cross-instance supersession | Refused. Owner history intact. The owner can still update. |
| `test_qc1_source_qualified.py` (12 tests) | n/a | Identical native keys; two scopes owning `*`; wildcard locality; source-qualified keys; unknown and missing coverage; stale and recovery; withdrawal; reconciliation reach; refused fact-id reuse with idempotent replay; pure rule table; graph-to-reader parity on random mixed-source states; lossless migration. |

**Mutation check:** each of four fixes was reverted separately and the targeted suites rerun. All four were caught.

| Reverted fix | Failures |
|---|---|
| Tenant-wide or covering-only requirement | 5 failed |
| Reconciliation reach | 2 failed |
| Ownership check | 2 failed |
| Tenant-wide certificate supersession | 4 failed |

**Full regression**, on a byte-exact LF export (`git -c core.autocrlf=false archive`), CPython 3.13.1:

| Run | Result |
|---|---|
| Default suite | 554 passed, 5 skipped |
| `verify_team.py` strict research stage | AT01 through `at01_store_adapter:real_store`, the SQLite ledger with this change: **558 passed, 1 skipped** (Neo4j driver absent) |
| Independent Oracle (frozen 94 neutral checkpoints) | **3,241 passed** |

A Windows `core.autocrlf=true` checkout, or a `git archive` made under it, rewrites the frozen fixture bytes and fails the Oracle digest check (`at01-replay-v1.json`). No fixture was changed. Use an LF export.

## 5. Integration changes to other members' tests

- `tests/test_durable_fresh.py::test_additive_upgrade_from_baseline_ledger` pinned exactly 8 applied migrations. Two arrive with this branch:
  - `0008_source_observation_and_freshness`, from my WS3/WS4 commit, which the productization squash did not include;
  - `0009`.
- The expectation is now 10, and the test also asserts that 0008 and 0009 are present, which makes it stricter.
- **For Abhishikth to review.**

## 6. Still open

| Item | Owner and status |
|---|---|
| Ratify the Q-C1 rule (§2), especially whether a source-qualified key may name its instance by token prefix. | Abhishikth, Antony. The prefix convention relies on the github-source-v1 and Jira `EntityId` token shape (`<system>:<instance>:<kind>:<native>`, with ledger `source_instance = <system>:<instance>`). A registry must make it explicit before production. |
| C-02 migration of pre-0009 facts with no observation (no `fact_owners` row) | Arnold. They behave as before until a connector writes them. A one-off ownership attestation is needed for live ledgers. |
| Q-C2 to Q-C5: certificate identity carrying mapping, generation and authority lineage | Proposed in `tide/coverage_registry.py`; not yet in the ledger certificate. |
| K-1 shared codec, S-1 fact-carried dependencies, N-1 publisher lineage, R-6 compiler fences | Unchanged here. Coordination items with Antony and Abhishikth (see the FI-1 response). |

## 7. Follow-up: migration 0010, per-scope fact assertions

0009 lets several scopes of one instance own the same `*` partition, for example two repositories of one GitHub instance. A reconciliation by repository 2 would then have treated repository 1's commits as missing from its snapshot, and closed them.

`0010_fact_assertions` adds the `fact_assertions` table and two independent protections:

- **Assertion tracking:** each scope records the facts it asserts. Reconciliation and `_held` reach only facts asserted by this scope, or by no scope yet.
- **Deletion guard:** a scope that stops asserting a shared fact (such as an author account seen by both repositories) only withdraws its own assertion. The fact closes when no scope asserts it.
- **Ordering:** the scope membership check runs before either step, so a scope can't delete a fact it doesn't hold.

**Tests:** `test_qc1_source_qualified::test_sibling_scope_reconciliation_never_closes_the_other_scopes_facts` and `::test_a_fact_shared_by_sibling_scopes_closes_only_when_no_scope_asserts_it`.

**Mutation:**

| Mutation | Failures |
|---|---|
| Deletion guard removed | 1 failed |
| Guard and filter removed | 2 failed |
| Filter alone removed | Covered by the guard, which is defense in depth |

## 8. Live provider leg: `benchmarks/live_ingestion/github_tide.py`

The pilot uses genuine GitHub REST ingestion through the existing `GitHubRepositoryAdapter` and `SyncRunner` into a new private ledger.

- **Safety:** public repositories only. The token comes from the environment, or `--anonymous` is passed explicitly.
- **Manifest:** counts, ids, digests and timings only.
- **Checks:** reconcile, replay, incremental sync, Q-C1 certification report, fresh B0 evaluation, and one attempt of the V3 `run_fresh` gate. No ACL certificate is minted, so the gate must fail closed.
