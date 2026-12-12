# TIDE storage, transaction and A2 interface proposal (r1)

| Field | Value |
|---|---|
| Status | **PROPOSAL. Team approval pending.** Nothing here is approved until it is recorded under [M §1.1] and [M §17.1]. |
| Author | Arnold Shibu (A2, temporal store, events, dependencies, ledger, outbox) |
| Date | 13 December 2026 |
| Responds to | Alen's r2 draft (`01c79be`) items O-12, O-13, O-16, O-21, O-24; Alen's guard question on D3; Abhishikth's R8 handoff and shared contracts C-02 to C-05, C-11 and C-16 (`bedaa51`); Antony's security review (`b6cd7b6`) |
| Governing documents | TIDE v1.0 [T]; Master Specification v2.0 [M]. [T] prevails for exact queries. |

## 0. Current state of my work

The TIDE v1.0 specification was not available to me when I started. My branch `phase-2-arnold` holds an
**uncommitted research prototype** in `backend/tide/`. It is a SQLite bitemporal store with predicate-aware
invalidation, and it passes 38 tests and an oracle-checked experiment. **It does not yet conform to the shared
contracts and is not a certified store.** Gaps:

| Area | Prototype | Required by [T], [M] or shared contracts | Action |
|---|---|---|---|
| Location | `backend/tide/` | `tide-research/tide/`, no `backend/` imports (PD-2) | Move to `tide-research/` and delete the `backend/` copy |
| Fact model | Untyped (subject, predicate, object) triples | Typed `FactVersion` / `IssueFactVersion` (C-02), with `FactReference`, `resource_id`, `SourceReference` and `time_basis` | Store the shared types from `tide/model.py` and `tide/issue_model.py`. Do not define my own. |
| Transaction time | Microsecond timestamps | Monotonic integer commit epochs [T §6.1] | Switch to integer epochs (§2.1) |
| Observation-only data | `observe` converts the observation time into the start of valid time | "Do not fabricate effective dates" [T §6.1] | Persist `TimeBasis.OBSERVED`. Such facts never support effective-time claims (O-24, §2.7). |
| Dependencies | Recorded automatically from reads | Logical guards come from Alen's `conservative_guards` (C-09). Record dependencies come from witnesses (C-10). | Persist and match the descriptors Alen supplies (§2.4) |
| Tenancy and policy | None | Tenant-scoped keys, tenant policy epoch, coverage (C-05, C-06) | Add both (§2.1, §2.3) |
| Naming | My labels A0, A1 and A2 | [T] defines A1–A4 as algorithms and B2, B4 and T0 as baselines | Relabel as B4-like (relation-wide), B2-like (record-only) and T0 |

These mechanisms carry over unchanged in substance:
- Append-only bitemporal storage that splits versions.
- Event write, invalidation and outbox committed in one transaction.
- Idempotency key with a payload hash: a reused key with a different payload is rejected.
- Deterministic replay.
- Checksummed migrations.
- Commit-time validation of a draft against changes committed after its read view. This is the "scoped fence"
  that R8 asks for.

## 1. Placement and ownership (agree with PD-2)

- My modules are `tide-research/tide/{store,temporal,events,dependencies,maintenance}.py` and
  `tide-research/migrations/`. They are standard library only, with no `backend/` imports and no changes to
  Phase 1.
- I **consume** Abhishikth's shared types. I do not redefine them. Any field I need goes to him as a proposed
  type change.
- The production PostgreSQL ledger (R02) starts only after the SQLite gates pass. It reuses the column layout
  in §3.

## 2. Proposed interfaces

### 2.1 Epochs and read context (C-04)

- **Commit epoch.** One store-wide integer, strictly increasing, assigned in the write transaction. It is
  `tx_from` and `tx_to` for every fact version. `SnapshotPoint.known_epoch` refers to it.
- **Per-tenant heads**, advanced in the same transaction as the change that moves them:
  - `data_epoch`: the last commit that changed the tenant's facts.
  - `policy_epoch`: the last ACL, membership or provider-rule change.
  - `coverage_generation`: the last change to scope completeness or watermarks.
  - `mapping_generation`: the last workflow mapping change.
- **Lineage.** The `store_lineage_id` changes on restore or replacement, so an old epoch never appears current
  after a restore (Antony's restore concern).
- `snapshot_id = "{store_lineage_id}:{committed_epoch}"`. It is an opaque identity, not a proof of atomicity
  (C-04).
- The read port returns
  `ReadContext{tenant, snapshot_id, committed_epoch, valid_at_utc, known_epoch, valid_selector, known_selector}`.
  - The caller resolves `NOW` once, from a trusted clock.
  - The store resolves `LATEST_KNOWN` to its committed head inside the same read transaction.
  - A fixed `known_epoch` greater than the head returns `unavailable`. It is never treated as exact.

### 2.2 Transactions (O-13, C-16)

- The store owns every physical transaction. It exposes exactly two units of work:
  - `store.read_view(tenant, selectors) -> ReadView`: one SQLite read transaction (WAL snapshot). It is
    released before inference or any remote call.
  - `store.write(tenant) -> UnitOfWork`: `BEGIN IMMEDIATE`, serialized. Used by `apply(event)`,
    `apply_policy_change(...)` and `install(...)`.
- **No implicit nesting.** A1 takes a `ReadView`; it never begins or commits a transaction. A3 holds the
  `ReadView` for evaluation, then calls `install` in a separate write unit protected by a fence (§2.6). This is
  the model Antony recommended for O-13/O-21. A3 does not hold a write lock open across compilation.

### 2.3 Snapshot and coverage readers (C-05)

`SqliteSnapshotReader` and `SqliteIssueSnapshotReader` implement the existing protocols in `tide/model.py`
and `tide/issue_snapshot.py`. No protocol change is needed for M1.

- Facts, coverage, mapping and `committed_epoch` all come from **one** read view.
- **Completeness is never inferred** from returned facts, or from a relation being present.
  - `Snapshot.complete` (and each relation in `IssueSnapshot.covered_relations`) is true only if every required
    partition (per C-05) is certified at `known_epoch`.
  - A partition is a `source_scopes` row with `completeness = complete`, no known gap, and a watermark at or
    beyond the scope sequence required by that epoch.
- Partition rules per template (proposed, needs Abhishikth's registry v1):
  - `service_owners`: the ownership scope of the service.
  - Issue List and Count:
    - the project scope;
    - the tenant's **unscoped-issue partition** (see §2.5);
    - the active mapping for the scope.
  - `issue_resolvers`:
    - the issue scope;
    - the `Resolves` scope;
    - the commit and author partitions reachable from the candidate links. These are certified at the
      repository level until finer partitions exist.
- Raw gap reasons and partition IDs stay internal (C-05).

### 2.4 Change events, record index and guard index (C-10, C-11)

`apply(event: ChangeEvent) -> Receipt` runs in one write unit:

1. **Deduplicate** on `(tenant, event_id)` using the payload hash.
   - Same hash: return the original receipt.
   - Different hash: reject as `idempotency_conflict`. Nothing is written.
2. **Validate the sequence** per `(tenant, source_instance, source_scope)`.
   - An older or equal sequence with the same content is a duplicate.
   - A gap marks the scope incomplete, which advances `coverage_generation`. The event is still recorded.
     Exactness for that scope is withheld until reconciliation closes the gap [T §8.2].
3. **Take the old image from the ledger**: the fact version that was current before this event. The
   connector's own claim about the previous state is not used. This turns most "unknown old image" cases into
   known images.
4. Close and split versions, write the new version, then advance `data_epoch` and any other affected heads.
5. **Look up record dependencies** on `(tenant, fact_id, old_version)`.
6. **Look up guards** against old OR new images (§2.5). If either image is unknown, apply broad invalidation.
7. Mark matched evidence `DIRTY`, write evidence rows (which image matched which posting), write the outbox
   message and return
   `Receipt{tenant, event_id, committed_epoch, status: applied | duplicate, dirty_count}`.

Any failure rolls back every step. This is tested by injecting a fault at each step (AT02).

### 2.5 Written guard-matching rule (O-12), including Alen's membership question

Image field states follow `ValueState`: an explicitly **absent** image (no old image on insert, no new image on
delete), a **known** value, or an **unknown or incomplete** field.

```text
match(guard, image):
    image is ABSENT                              -> no match           ("match(None) is empty", T §8.2)
    guard.tenant != image.tenant                 -> no match
    guard.relation != image.relation             -> no match
    guard.key_value is WILDCARD                  -> match
    image[guard.key_kind] is UNKNOWN             -> BROAD (tenant, relation) invalidation
    guard.key_value is UNSCOPED and the field is explicitly empty -> match
    typed equality image[guard.key_kind] == guard.key_value       -> match
    otherwise                                    -> no match

event matches posting P  iff  match(P, old_image) or match(P, new_image)
insert: old image ABSENT · delete: new image ABSENT · update: both images
```

**Alen's concern, confirmed and extended.** `issue.project_id = P` alone is not a covering guard set for Issue
List and Count.

| Case | Covered by `project_id = P` alone? | Proposal |
|---|---|---|
| Move from P to Q | Yes, if the old image is known: the old image matches P and the new image matches Q. | The old image comes from the ledger (§2.4, step 3), so it is known whenever the store held the issue. |
| Issue whose project changes from unset to P, or from P to unset | Yes, through the image that holds P | No change needed |
| Issue with an unknown or missing project | **No.** Under C-03 an undecidable member can change P's outcome between `exact` and `insufficient_data` without any P-keyed image. | Add the key kind `UNSCOPED`: guard `(tenant, issue, project_id = UNSCOPED)` alongside `project_id = P`. Unknown fields fall back to broad invalidation. |
| Mapping change for scope P (enum remap) with no issue event | **No** | Add the guard `(tenant, workflow_mapping, scope = P)`. A mapping change emits a mapping event and advances `mapping_generation`. |
| Issue that is a repository-scoped GitHub issue | Depends on the identity rules | Key on the canonical scope `EntityId` (project or repository), never on display names (C-02). |
| Resolvers | C-09: `issue_id` on `Issue` and `Resolves`, wildcard on `CommitWithAuthor` and `Author` | Agree. Narrower commit guards come later, with a parity test. |

### 2.6 Atomic install and fence (O-21, C-16)

`install(read_ctx, expected_fence, draft) -> installed | bypassed | stale | unavailable` runs in one write unit.

- `expected_fence` = `(tenant, store_lineage_id, data_epoch, policy_epoch, coverage_generation,
  mapping_generation, key_schema_version)`, captured in the same `ReadView` as the evaluation.
- **At commit:** if the current heads differ from the fence, return `stale` and write nothing.
- **Otherwise,** in a single unit:
  1. Delete the old bundle, witnesses, record dependencies and guard postings.
  2. Insert the complete new set.
  3. Enforce the configured byte and entry ceilings (C-15). Exceeding them returns `bypassed` and writes
     nothing.
- A reader sees either the entire old set or the entire new set.
- **Initial fence: tenant heads (conservative).**
- **Later option, behind a flag with parity tests: the scoped fence.** Replace the head comparison with a check
  of every change committed after `read_ctx.committed_epoch` against the draft's own guards and record
  dependencies. This is the commit-time validation my prototype already tests. It lets unrelated updates leave
  the draft installable.

### 2.7 Observed-time facts (O-24)

- `time_basis` (`effective` | `observed`) is a stored column on every fact version.
- An observation-only connector writes `observed` facts with `observed_at`. It never writes a fabricated
  `valid_from`.
- `TemporalFact.effective_at` already excludes `observed` facts. The readers return them, so the evaluator and
  oracle can abstain explicitly rather than silently dropping them.
- My prototype found that late and out-of-order observations need each observation point recorded to stay
  order independent. That property is kept for `observed` facts.

### 2.8 Policy persistence (C-06 side)

`apply_policy_change(change)` atomically:
- persists grants, denies, memberships or provider rules;
- advances the tenant `policy_epoch`;
- advances `coverage_generation` if reachable scope changes.

The semantics are Antony's. I only guarantee atomicity and monotonic epochs.

### 2.9 Projections (R02, after M1)

- An outbox row is written in every applied unit.
- The `projection_state` table holds `(tenant, scope, projection, data_epoch, last_success, failure)`.
  Consumers are idempotent, keyed by `(fact_id, version)`. A watermark moves only on success.
- A projection is never certified for exact use unless its watermark is at or beyond the requested epoch [T §5].

## 3. Physical tables (SQLite now; PostgreSQL-compatible types)

The tables follow [T §11]:
- `fact_versions`, `events`, `source_scopes`, `epochs`, `evidence`, `witnesses`, `record_dependencies`,
  `predicate_guards`, `resource_acl`.
- Plus `tenant_heads`, `workflow_mappings`, `outbox`, `projection_state` and `schema_migrations`.

Additional rules:
- Every key is tenant-prefixed.
- `fact_versions` adds `time_basis` and `source_sequence`.
- `predicate_guards` uses `(tenant, relation, key_kind, key_value | '*' | UNSCOPED, evidence_id)`, with a
  reverse index on `(tenant, relation, key_kind, key_value)`.

## 4. What I need, and what I can deliver without waiting

| Need | From | Blocks |
|---|---|---|
| Registry v1: relations, join keys, enums, partition rules per template (O-1 to O-5) | Abhishikth | Coverage rules in §2.3 |
| Approval of the commit-epoch, heads and fence shape (§2.1, §2.6) | All four | `install` API version |
| Guard descriptor and key kinds incl. `UNSCOPED` and the mapping guard; review of §2.5 | Alen | Guard index, I4 parity tests |
| Policy-change event shape and epoch semantics; coverage-loss notification | Antony | `apply_policy_change` |
| Push of D3 (`cc0d94c` is not on `origin`) | Alen | Parity tests against the D3 guard reasoning |
| Neutral AT01 checkpoint fixtures for the store adapter | Abhishikth / Alen | Real-store AT01 |

**Delivery order:**
1. **Fixture-backed `SnapshotReader` and `IssueSnapshotReader`** over the SQLite ledger, implementing C-04 and
   C-05. This unblocks real-store AT01 first.
2. **`apply(event)`** with deduplication, sequence and gap handling, ledger-derived old images, coverage
   generations and receipts. Covers AT02: duplicate, reordered and crash-replay events.
3. **Record and guard index plus the §2.5 matcher**, with I4 parity tests run alongside Alen's generator.
4. **`install` with the tenant-head fence**, tested with a concurrent event between read and install,
   fault injection at each stage, and readers seeing only old or new complete sets.
5. **PostgreSQL ledger, outbox worker and Neo4j projection watermarks** (R02), only after steps 1–4 pass.
