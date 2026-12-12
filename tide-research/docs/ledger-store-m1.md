# M1 · SQLite ledger and certified snapshot readers (Arnold)

**For team review.** This is the store side of contracts C-02 to C-05, implementing proposal r1 §2.1–§2.3
(`docs/phase 2/TIDE_Storage_Transaction_Proposal_Arnold_r1.md`, commit `9c819c1`). It uses only the standard
library and `tide/` imports nothing from `backend/`. It implements Abhishikth's existing `SnapshotReader` and
`IssueSnapshotReader` protocols unchanged.

| File | Purpose |
| --- | --- |
| `tide/store.py` | `Ledger` (atomic units, invariants, coverage, mappings, read views); `SqliteSnapshotReader`, `SqliteIssueSnapshotReader` |
| `tide/store_codec.py` | Lossless encoding of the shared typed facts (`FactVersion`, `IssueFactVersion` and their fields) |
| `migrations/ledger/0001_ledger_core.sql` | Schema revision 1, applied with checksums |
| `tests/at01_store_adapter.py` | AT01 real-store lane adapter |
| `tests/test_ledger_store.py` | Invariant and reader tests |

## Run

```powershell
python -m pytest -q --strict-config --strict-markers tide-research/tests
$env:TIDE_AT01_STORE = 'at01_store_adapter:real_store'
python -m pytest -q -rs tide-research/tests/test_at01_integration.py
```

Result on this branch:
- **All 94 AT01 checkpoints pass in the `real-store/synthetic-policy` lane**: 74 exact, 16 insufficient-data and
  4 unavailable, all matching the hand labels.
- The full suite reports 128 passed and 4 skipped (the lanes that need the policy adapter and the oracle).

## Interfaces

**Write units.** Each runs in one `BEGIN IMMEDIATE` transaction and is idempotent by `unit_id`.
- `restore(tenant, versions, head_epoch, coverage, mappings, unit_id)`:
  - bootstraps an empty ledger;
  - is ledger-wide (any tenant's versions);
  - starts a new lineage.
- `commit(tenant, epoch, insert, close, coverage, unit_id)`: one unit above the head.
  - New versions start at `epoch` and are open.
  - The only change allowed to existing data is closing an open version.
- `apply_version_images(tenant, epoch, images, unit_id)`: classifies externally supplied images as insert,
  closure or duplicate. Anything else is rejected.

**Reads.**
- `read_view(tenant)` opens one SQLite read transaction (WAL snapshot). Head, lineage, facts, coverage and
  mapping all come from that view.
- `snapshot_id = "{lineage_id}:{head}"` and `committed_epoch = head`.

**Readers.** Both raise `LedgerUnavailable` for:
- a `known_epoch` above the head;
- an ambiguous or tampered mapping pin.

Callers map `LedgerUnavailable` to `unavailable`.

## Invariants (tested)

| # | Invariant | Test |
| --- | --- | --- |
| L1 | Append-only history. An identical re-delivery is a no-op. Changed content under an existing key, a rewritten closure or a double closure is rejected. | `test_history_is_append_only_and_redelivery_is_idempotent` |
| L2 | At most one effective version per logical fact at any bitemporal point (C-02). Disjoint correction slices are allowed. | `test_overlapping_effective_versions_are_rejected` |
| L3 | A failed unit writes nothing: no versions, closures, coverage, heads or commit record. | `test_failed_unit_writes_nothing` |
| L4 | Commit epochs are global and strictly increasing. A reused unit id with the same payload returns the original epoch; with a different payload it is rejected. | `test_epochs_increase_and_units_are_idempotent` |
| L5 | A read view is stable while writers commit. Concurrent snapshots never contain uncommitted metadata: 3 readers against 58 commits, observing 11 distinct heads. | `test_read_view_is_stable_while_a_writer_commits`, `test_concurrent_snapshots_never_see_uncommitted_metadata` |
| L6 | Coverage is explicit and versioned in transaction time. It is never inferred from facts. An incomplete certificate on either the key or the whole relation wins. A certified empty scope is exact-empty. | `test_coverage_is_explicit_versioned_and_incomplete_wins` |
| L7 | A restore starts a new lineage, so equal epochs from different lineages never share a snapshot id. Restore is refused on a non-empty ledger. | `test_restore_needs_an_empty_ledger_and_starts_a_new_lineage` |

The codec round-trips every fact in every AT01 fixture, across all five relations
(`test_codec_round_trips_every_fixture_fact`).

## What this does not yet certify

- **Coverage in AT01 is set from the fixture's `complete` flag.** The ledger stores and enforces certificates;
  it does not yet derive them. Real certification comes from source scopes, sequence gaps and reconciliation in
  `apply(ChangeEvent)` (proposal r1 §2.4), which is the next delivery.
- **Partition rules are provisional.** For example, resolver commit and author partitions are certified
  relation-wide. They will be replaced by template registry v1 (O-1 to O-5). Candidate reads are deliberately
  broad: the whole template relation set, narrowed only by the ownership `service_id`.
- ~~Not implemented yet: policy persistence, guard and record indexes, `install` and its fence, and the outbox.~~
  Delivered in M2: see [phase2-arnold-m2.md](phase2-arnold-m2.md).
- **Single-node SQLite only.** Multi-writer deployment would need a server ledger (R02); M2 records the
  measurements that decide whether that is justified.
