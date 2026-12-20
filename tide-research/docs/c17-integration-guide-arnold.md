# C-17 application integration guide (A2 side)

| | |
|---|---|
| For | Abhishikth (durable fresh-query integration), with Antony (authorization binding, dispatch-time validation) |
| A2 interfaces | `phase-2-arnold`: `tide/store.py`, `tide/maintenance.py`, `tide/release.py`, `tide/ops.py` |
| A3 extensions | `antony-phase-2` at `5b84924`: `release.py` adds `seal(binding=)`, `claim(recipient=)` and recipient-bound recovery; migration `0006_release_binding.sql`. Your `feature/abhishikth-durable-fresh-integration` (`e491d98`) is built on that tree |
| Rule | One release implementation (`tide/release.py`). This guide describes it and adds nothing beside it |

All interfaces below are **supported** unless marked otherwise. A name starting with `_` is private to its owner
and may change without notice.

## 1. Certified temporal snapshots

| Call | Returns | Use |
|---|---|---|
| `Ledger(path)` | Ledger; applies migrations, `WAL`, single writer | One per process and file; thread-safe through short connections |
| `SqliteIssueSnapshotReader(ledger).snapshot_and_fence(tenant=, query=, point=)` | `(IssueSnapshot, Fence)`, read in **one** view | The certified read for List, Count and Resolvers. `snapshot.covered` names the certified relations; `snapshot.committed_epoch` is the view head |
| `SqliteSnapshotReader(ledger).snapshot_and_fence(...)` | `(Snapshot, Fence)` | Same, for `service_owners` |
| `ledger.read_view(tenant)` | `ReadView` context | `fence()`, `certify(relation, key, point)`, `certification(...)` (every certificate, frontier and missing partition, for audit and A1 metadata), `certify_fresh(...)`, `fresh_through(...)` |
| `Maintenance(ledger).fence(tenant)` | `Fence(tenant, lineage_id, data_epoch, policy_epoch, coverage_generation, mapping_generation)` | Compare before installing or sealing; unchanged shape (Antony's `team.py` compares it) |

**Rules.**
- **Certified means certified for the point.** Certificates carry a valid-time interval and follow the move
  frontier: a partition is certified only if every partition of its relation and source instance registered
  by `known_epoch` is certified.
- **History is never inferred from a current-state listing.** A connector certificate starts at the scope's
  continuous observation period unless history is attested.
- **Freshness is separate.** `certify` does not look at freshness. If the request asks for "complete through
  `valid_at`", use `certify_fresh(relation, key, point)`, which also needs `valid_at <= fresh_through`.
  Direct coverage claims (fixtures) have no feed and are not freshness-tracked.
- **Latest-mode reads.** The point is chosen before the view opens. For a latest answer, require
  `point.known_epoch >= fence.data_epoch` (equivalently, re-read if a commit landed in between). A2 install
  enforces exactly this (R-4); a seal of a LATEST answer should apply the same test (coordination item 3).

## 2. Fenced installation (A2 evidence)

Production installation stays disabled (A1-M0 r2, J-3). These are the interfaces A3 already uses for
`evidence_key` binding and that tests use:

| Call | Behaviour |
|---|---|
| `Maintenance.install(fence, EvidenceDraft(tenant, canonical_key, result, witnesses, record_dependencies, guards, compile_epoch, coverage=(), expires_at=None, sources=()))` | `"installed"`, `"stale"` (fence moved, or `compile_epoch < fence.data_epoch`) or `"bypassed"` (over `max_evidence_bytes`). Raises `LedgerIntegrityError` on: an index slot held by another full key (R-2); a reference to an unknown version; a cited source that no dependent version carries (S-1); no guards |
| `Maintenance.reusable(tenant, key, at=None)` | The entry only if READY, same lineage and same policy, coverage and mapping generations; with `at`, not expired |
| `Maintenance.lookup(tenant, key)` / `evict(tenant, key)` | Exact key; `evict` removes only that key's entry and postings (R-2) |

`compile_epoch` is the known epoch you evaluated at (`snapshot.point.known_epoch`), not the fence's data epoch.

## 3. Durable release sealing

`ReleaseStore(ledger, *, clock=None, allow_redelivery=False)`

`seal(fence, authority, request_digest, response, *, ttl_seconds, authority_check, evidence_key=None)` (and, on
Antony's tree, `binding=` for `a3:` request digests). One `BEGIN IMMEDIATE`, excluding every ledger writer and
policy publisher, in this order:
1. full fence;
2. pinned policy epoch equals the committed one;
3. binds the policy authority lineage and the tenant's ACL observations;
4. the bound evidence, if named, must be reusable;
5. your `authority_check()`, which must be local and non-blocking;
6. stores the exact bytes under `release_id_for(...)`.

A retry of the same decision returns the same release unchanged.

- `Authority(tenant, principal_id, policy_epoch, generation=None, scope=(), policy_lineage=None,
  acl_certification=None)`. Leave the last two as None and the seal binds the committed values; values you
  give must match them.
- `ReleaseRefused.reason` is internal. Return only `Release.public()` (id and coarse status) to clients (row 8).

## 4. Exclusive dispatch claims

| Call | Behaviour |
|---|---|
| `claim(release_id, *, authority_check)` (Antony: `recipient=`) | `Claim(release_id, token, payload)` for exactly one worker; `None` if already dispatched; `ReleaseRefused("claimed")` while another holds it; the void reason if voided. Rechecks lineages, deadline, policy epoch (row 5: any change voids), ACL observations, bound evidence, byte digest and authority. On Antony's tree an `a3:`-bound release needs the authenticated `recipient` (`recipient_required`, `wrong_recipient`) |
| `complete(claim)` | After the receiver acknowledged. Idempotent for the token holder, refused for anyone else. Bytes are deleted, the digest kept |
| `dispatch(release_id, send, *, authority_check)` | `claim`, then `send(release_id, bytes)`, then `complete`. If `send` raises, the release stays `dispatching` (ambiguous) |

## 5. Crash and restart recovery

`recover(send, *, authority_check_for, redeliver=False, min_claim_age_seconds=0.0)` returns
`{release_id: outcome}`.

- `sealed` releases are dispatched after the normal rechecks.
- A `dispatching` release older than `min_claim_age_seconds` is voided with `ambiguous_after_crash`. The
  application evaluates and seals again, which creates a new attempt id. Use the worker lease as
  `min_claim_age_seconds` when other workers may be alive, and 0 only after a single-process restart.
- Redelivery of the same bytes needs `allow_redelivery=True`, which requires an approved receiver
  deduplication protocol.
- On Antony's tree, recipient-bound releases are reported `pending:` because recovery cannot claim without the
  recipient.

**Your integration must call `recover` at start-up and periodically.** `durable_fresh.py` at `e491d98` claims
and completes, but nothing calls `recover`.

## 6. Restore and lineage handling

| Call | Effect |
|---|---|
| `ops.backup(ledger, destination)` | Online consistent copy, verified by digest; never overwrites |
| `ops.restore(backup, destination)` | Verifies the backup, then in one transaction before any reader: new data lineage, new policy lineage, READY evidence dirtied (`restore`), undispatched releases voided (`lineage`) |
| `Maintenance.rotate_policy_lineage(reason)` | Policy authority restored without a ledger restore: every policy epoch advances, READY evidence dirtied (`policy_lineage`), undispatched releases voided |
| `ops.verify(path)` | Integrity, commit-log bounds, L2 overlaps, orphan postings and (new) at most one open mapping revision per scope |

After either rotation, a fence, pin or seal from the old lineage never installs (`stale`) and never claims (the
release is voided). Re-evaluate and re-seal. Connector cursors and scope state are restored with the data, so
ingestion resumes incrementally (`test_restore_resumes_ingestion_in_a_new_lineage_and_rotation_dirties_everything`).

## 7. Migrations when the branches meet

Ledger migrations are tracked by full file stem and applied in filename order:
- `0006_release_binding` (Antony) sorts before `0006_vt_certificates_and_event_completeness` (mine), so the two
  do not collide;
- `0007_release_authority_and_claims` is shared;
- `0008_source_observation_and_freshness` (new, mine) rebuilds `change_events` to allow `stale_not_applied`.
  It copies every row and touches no release table.

A ledger created on either branch upgrades by applying the other's pending files.

## 8. Coordination items (Antony)

1. **Private entry points.** `durable_fresh.py` imports `_prepare_fresh`, `_evaluate_fresh` and `_seal_fresh`
   from `tide.guarded`. Either Antony publishes them as supported, or the integration calls `guarded.fresh(...)`
   and `authorized_claim(...)` only.
2. **Claim-time authority.** `authorized_claim` passes `authority_check=lambda: True` and relies on the binding
   re-acquisition inside `claim` (`_bound`, `certified_acl.acquire`). That is Antony's design; A2 only asks
   that it is recorded as the dispatch-time validation of record.
3. **LATEST.** The seal should refuse a LATEST answer whose `point.known_epoch` is below `fence.data_epoch`, the
   rule A2 install now applies.
4. **Publisher rotation (A1-M0 r2, N-1 trigger 3).** An ACL publication with a new publisher or upstream lineage
   should rotate the policy lineage in the same transaction, on both publication paths.

## 9. Not provided

- No second release store or queue.
- No production A1 install.
- No guarded reuse in production.
- No network sending: `send` is yours, and must deliver at most once per claim.
