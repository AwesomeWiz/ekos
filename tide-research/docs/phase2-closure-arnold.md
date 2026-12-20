# Phase 2 closure, A2 side (Arnold) · 15 December 2026

| | |
|---|---|
| Handoff | [shared-contract-closure.md](shared-contract-closure.md) (candidate 1), "Remaining work: Arnold must certify VT partitions and missed moves, guarantee old/new event completeness and provide durable data fencing. Test restore and delayed reconciliation against historical answers." |
| Branch | `phase-2-arnold`, built on `phase-2-integration` `6fbac88` (merged without conflicts in `dd92c02`) |
| Code commits | `da6230d` (A–E, G) · `65e55c6` (C-17 recovery) · `15707f8` (F) · `c428701` (live Neo4j test) · `e2220d4`, `64a7fcf` (experiment provenance) · `b603c86` (C-17 amendments after Antony's review) |
| Experiment | [experiment-6400-differential.md](experiment-6400-differential.md), results in `bench/results-oracle-crosscheck-closure.json` |
| Earlier milestone | [phase2-arnold-m2.md](phase2-arnold-m2.md) |

Nothing in this document has been approved by the team. P-14, registry v1, C-09 and C-17 are still
open (closure handoff: "No unanimous decision is recorded on any of these revisions"). Where an
implementation choice depends on one of them, this document says so and the conservative choice is
kept.

## 1. Requirement status

| | Requirement | Status | Evidence | What remains |
|---|---|---|---|---|
| A | Valid-time-qualified partition certification, four templates | Implemented | `test_certification_vt.py` (14): positive, negative and boundary cases for every template | Registry v1 approval. The graph reader filters by VT but does not apply the move frontier (§13) |
| B | Complete old/new change events (updates, deletes, moves, late, duplicates, gaps, unknown) | Implemented | `test_closure_a2.py` B tests (6), `test_maintenance_a2.py` (25, unchanged) | — |
| C | Missed project-move detection | Implemented: write side, reconciliation and read side | `test_closure_a2.py` C tests (6), frontier tests in `test_certification_vt.py` (4) | Only the Jira adapter can classify vanished facts (`locate`). GitHub and ownership adapters keep absence = deletion (§13) |
| D | Historical correction and reconciliation; VT and TT independent; no silent overwrite | Implemented | `test_closure_a2.py` D tests (4), windowed reconciliation tests (4) | — |
| E | Coverage loss: explicit unknown, cache invalidation, recertify only on new evidence | Implemented | `test_closure_a2.py` E tests (5) | — |
| F | Production A1 evidence compatibility | Partial: no production A1 exists | `test_a1_reference_compat.py` (2) against Alen's D3 reference compiler | Production A1 (Alen). Three documented incompatibilities (§4) |
| G | Fenced installation and complete invalidation | Implemented for one SQLite writer; dispatch claims verified across processes | `test_closure_a2.py` G tests (3), `test_release.py` (31) | Cross-host workers not verified (§9, §13) |
| — | C-17 release coordination with Antony | Antony reviewed all eight rows: 5 and 6 approved, the rest amended. Amendments implemented on the storage side | §10, `test_release.py` (31) | A3 adapter and joint regression with Antony; cross-host workers |
| — | 6,400-state differential experiment | Published and reproduced | §11 | — |

## 2. Files

| File | Change |
|---|---|
| `migrations/ledger/0006_vt_certificates_and_event_completeness.sql` | New, additive only. Certificate interval, source instance, scope, generation and watermark on `coverage`; scope generation and window; partition registration epoch; new tables `event_rejections`, `move_audit` and `coverage_dependencies`; evidence lineage and expiry; release decision key and attempt |
| `tide/store.py` | Policy authority lineage; `CoverageClaim` VT bounds; `PartitionCertificate`, `Certification`; `ReadView.certified/frontier/certify/certification`; readers certify through the frontier and expose `certification(...)` reports |
| `tide/maintenance.py` | Old/new image comparison across partitions; `submit` (durable rejections); windowed reconciliation with `moved_out`; coverage-loss dirtying; lineage and expiry on evidence; declared coverage dependencies |
| `tide/connectors/core.py`, `tide/connectors/jira.py` | Vanished-fact classification during reconciliation (`locate`); `history_since`; `refresh_permissions` (fence before fetch) |
| `tide/graph.py` | Graph coverage honours certificate intervals |
| `tide/ops.py` | `restore` invalidates evidence, voids releases and rotates the policy lineage in the same transaction as the data lineage rotation |
| `tide/release.py` | Crash recovery discards ambiguous deliveries by default; attempts per decision key; Antony's amendments: exclusive claims, durable authority record, policy lineage binding, retry rechecks, public view, optional evidence binding |
| `migrations/ledger/0007_release_authority_and_claims.sql` | New, additive only. Policy authority lineage; authority record, claim and evidence columns on `releases` |
| `tests/release_claim_probe.py` | Worker process for the multiprocess claim test |
| `tests/test_certification_vt.py`, `tests/test_closure_a2.py`, `tests/test_a1_reference_compat.py` | New (14, 24 and 2 tests) |
| `tests/test_projection_neo4j_live.py` | New, opt-in (2 tests, 4 cases with parametrization) |
| `tests/test_graph.py`, `tests/test_release.py` | One and 18 tests added. One existing release test now passes `redeliver=True` and builds its store with `allow_redelivery=True`; its assertions are unchanged (§10, row 6) |
| `tests/oracle_packets.py`, `tests/oracle_evidence_probe.py` | Packet exporter moved out of the bench so tests can share it; `python -I` probe for the D3 reference compiler |
| `bench/cross_check_oracle.py` | Uses the shared exporter; defaults to the integrated `tide-oracle/`; records tide and oracle commits in the report |

Not changed: Antony's `tide/team.py`, `tide/resolver.py`, `tide/security.py` and `tide/r8.py`; Abhishikth's
B0 evaluator and registry; anything under `tide-oracle/`. `origin/antony-phase-2` (`edc2fca`) has the same
`tide/` tree as `6fbac88`, so no newer implementation of his was overwritten.

## 3. Design decisions

**Certificates are VT-qualified and silent outside their interval.** A certificate covers the half-open
interval `[valid_from, valid_to)` and also records source instance, scope, reconciliation generation and
watermark. A partition is certified at `(valid_at, known_epoch)` only if every certificate visible at
`known_epoch` is complete and covers `valid_at`. Outside the interval the partition is uncertified, so the
answer is `insufficient_data`, never an empty exact answer. An empty interval is rejected when the claim is
built. Rows written before 0006 have NULL bounds, meaning unbounded, so existing answers and unit hashes do
not change.

**Move frontier.** When a fact moves from project P to Q, only the destination scope's feed reports it.
If Q's scope has a gap, the ledger still places the fact in P, and P's own certificate cannot detect that.
So a partition owned by a connector scope is certified only if every partition of the same relation and
source instance registered by `known_epoch` is also certified at that instant. Registration epochs are
stored, so a scope registered later does not change earlier answers (TT reproducibility). Direct claims
(restore and AT01 loads, with no scope) have no frontier. This is deliberately conservative: in the
differential experiment it turns some exact answers into `insufficient_data` (§11).

**Absence is classified, not assumed.** Reconciliation used to treat a fact missing from a scope's listing
as deleted. That is still the contract for adapters without `locate`. When the adapter offers
`locate(fact_id)`:

- not found: deletion;
- found outside the scope: `moved_out`, and the silent destination is decertified until it reconciles;
- found still inside the scope: the listing and the record disagree, so the scope is marked as having a gap
  and is not certified;
- unreachable: the scope is marked as having a gap and is not certified.

**Withdrawn history decertifies both scopes.** If an upsert closes VT history that another scope certifies
and no new version re-asserts it anywhere, the system cannot tell a real withdrawal from a partial image.
Both the owning scope and the reporting scope (`self_gap`) are decertified until they reconcile. If a new
version covers the region elsewhere, it is a move: audited only. Deletions are the source's own assertion and
are only audited. Every case is written to `move_audit`.

**Windowed reconciliation.** `history_since` becomes the certificate's lower bound. Versions that lie
entirely outside the window are retained; a reconciliation never deletes history it does not speak for.
Each reconciliation increments the scope generation.

**Rejections are durable.** `Maintenance.submit` records every rejected delivery in `event_rejections`,
with an attempt count and first and last epoch, and decertifies the scope. An event ID therefore always ends
up in `change_events` or `event_rejections`.

**Coverage loss is a dependency change.** `mark_gap` (alias `coverage_lost`) dirties evidence through three
routes:

- guards on any partition key in the affected frontier, or on `*`;
- declared `coverage_dependencies`;
- record dependencies on facts stored in those partitions.

Evidence is bound to the data lineage and an optional expiry, and `reusable` refuses evidence that fails
either check.

**Restore invalidates before reads.** One `BEGIN IMMEDIATE` transaction:

1. sets the new lineage;
2. invalidates every READY evidence entry (reason `restore`);
3. voids every sealed or dispatching release (reason `lineage`).

**Conservative guards are unchanged.** `project_id=P`, `project_id=<unscoped>`, `@time_basis=observed` and
`issue.*` are kept exactly as before. Ambiguous membership produces `insufficient_data`. P-14 is not resolved
here (§11, §13).

## 4. A1 evidence compatibility (requirement F)

**No production A1 exists.** The handoff assigns production A1 to Alen and lists "No production A1" as a
remaining gate. There are no production A1 fixtures to load, so none were substituted. The only real
artifact that emits the agreed `EvidenceBundleDraft` shape is Alen's oracle reference compiler (D3,
`tide_oracle.compiler`). `test_a1_reference_compat.py` runs it in a `python -I` subprocess (no oracle code
is imported by `tide` or by the test), maps each bundle onto A2's `EvidenceDraft`, installs it under the
fence of the exported read, and checks invalidation. This is a check of shape and storage, not production
evidence.

| Reference bundle | A2 `EvidenceDraft` |
|---|---|
| `payload` plus `status` | `result`: must equal fresh B0 on the same ledger state |
| `rows[i].witnesses[j][*].fact` | `witnesses` as (row, witness, `FactReference`) |
| `dependencies.records` | `record_dependencies`: must include every witness |
| `guards`, tenant-qualified | `guards`; A2 binds the tenant outside the guard (all equal T) |
| `epochs.compile` | `compiled_epoch` |
| `expiry.expires_at` | `expires_at` |
| `coverage_ref.required_partitions` | null in packet v1; taken from A2's own `certification(...)` frontier |

Results: the List and Count bundles install, are reusable, and both become DIRTY when a witnessed fact
changes. Under coverage loss the reference compiler abstains, with no bundle to install.

Incompatibilities to resolve with Alen before production installation:

1. `coverage_ref.required_partitions` is null in packet v1 (oracle E-5).
2. Source dependencies have no A2 index yet. Records, guards and coverage do.
3. A2 keys evidence by an opaque string. The canonical C-14 key is still a draft.

## 5. Certification results for the four templates

Each template uses the first certified AT01 checkpoint whose unbounded answer is exact (neutral fixtures, not
production data). It is loaded into a real SQLite ledger with every certificate bounded to the interval below
and evaluated with B0. `t` is the checkpoint's `valid_at`.

| Interval | Kind | service_owners | open_high_priority | count_open_high_priority | issue_resolvers |
|---|---|---|---|---|---|
| `[t-1d, t+1d)` | positive | exact | exact | exact | exact |
| `[t-1d, ∞)` | positive | exact | exact | exact | exact |
| `(-∞, t+1d)` | positive | exact | exact | exact | exact |
| `[t, t+1d)` | boundary (inclusive) | exact | exact | exact | exact |
| `[t-1d, t+1µs)` | boundary | exact | exact | exact | exact |
| `[t-1d, t)` | boundary (exclusive) | insufficient | insufficient | insufficient | insufficient |
| `[t-10d, t-5d)` | negative | insufficient | insufficient | insufficient | insufficient |
| `[t+1µs, ∞)` | negative | insufficient | insufficient | insufficient | insufficient |

"Exact" means identical to the unbounded baseline, including rows and witnesses. The certification report
names every certificate and the missing partitions. For issue_resolvers it covers all four relations in
order: issue, resolves, commit_with_author, author. One microsecond before the lower bound the partitions are
reported uncertified; for service_owners the missing ownership partition is named.

Scope lanes (A2 maintenance):

- a sibling scope's gap decertifies membership, reproducibly at the old epoch;
- a scope registered later does not change earlier answers;
- the frontier is per source instance;
- direct claims have no frontier.

## 6. Missed-move verification

| Test | What it shows |
|---|---|
| `test_a_move_dirties_evidence_through_both_images_and_is_audited` | Evidence for both P and Q goes DIRTY; `move_audit` records `moved` |
| `test_a_partial_move_image_decertifies_both_scopes_until_history_is_restored` | Withdrawn history without replacement: both scopes become `gap` and answers are insufficient until both reconcile |
| `test_a_move_confirmed_during_reconciliation_decertifies_the_silent_destination` | `moved_out` decertifies the destination whose feed did not report the arrival |
| `test_moved_out_facts_must_actually_have_left` | `moved_out` with drafts still inside the scope is refused |
| `test_jira_reconciliation_detects_a_move_the_destination_feed_missed` | End to end with the Jira adapter on a fake HTTP transport: P-100 reconciles, the issue is found in P-200 by `locate`, P-100 history is kept and P-200 is decertified |
| `test_jira_reconciliation_does_not_certify_when_a_vanished_issue_cannot_be_classified` | `locate` fails: nothing is deleted and the scope is not certified |
| `test_jira_reconciliation_deletes_an_issue_the_source_reports_gone` | `locate` returns 404: deletion as before |
| Frontier tests (`test_certification_vt.py`) | Read side: a missed arrival in a sibling scope makes membership insufficient |

The M2 limitation ("If a project move was missed, reconciliation of the old project can delete the fact's
history") is fixed for adapters with `locate`. It still applies to adapters without it.

## 7. Historical correction and reconciliation

- A backdated correction appends new TT versions. Answers at earlier `known_epoch` values are unchanged.
- Rewriting a stored version with a different payload is rejected (L1) and recorded, never overwritten.
- A late correction leaves the scope uncertified until reconciliation.
- Windowed reconciliation certifies only `[history_since, ∞)`, keeps versions outside the window, and still
  deletes absent facts when unbounded.
- `test_restore_and_delayed_reconciliation_reproduce_historical_answers` covers three queries × three
  instants × every epoch. After a backup and restore the whole grid is identical. A delayed reconciliation
  that arrives after the restore leaves every earlier epoch unchanged and changes only the new epoch.

## 8. Coverage loss

- `coverage_lost` makes the answer `insufficient_data`, not an empty exact answer, and dirties evidence.
- Losing a sibling scope (the frontier) dirties membership evidence for P.
- Declared `coverage_dependencies` are dirtied.
- A scope that has never reconciled proves nothing.
- service_owners: losing ownership coverage gives `insufficient_data` and dirties evidence.
- Recertification happens only through a reconciliation, which writes a new generation. No timer or
  default restores certification.

## 9. Fencing and invalidation

- **Fence before fetching permissions.** `SyncRunner.refresh_permissions` reads the fence, fetches the denied
  set, then publishes with `expected=pin`. If another publisher wins the race, the publish is refused and
  retried under a new fence. When retries run out it raises, and the racing publisher's epoch stands.
- **Stale workers cannot install.** Four threads read under one fence; a writer commits; all four installs
  return `stale`. Four new readers then all install. This test uses real threads and separate connections to
  one SQLite file in one process.
- **Restore.** Evidence goes DIRTY with reason `restore`, a pre-restore fence never installs, and open
  releases void with reason `lineage`. A projection built from the old lineage refuses to run until rebuilt.
  This is unit-tested, and was checked on a real Neo4j server (§12).
- **Exclusive dispatch.** Eight OS processes racing for one sealed release on one SQLite file: exactly one
  claims and sends, the other seven are refused (`claimed`), and the record ends `dispatched` after one
  attempt (§10, row 7).
- **Not claimed.** Workers on more than one host. SQLite allows one writer at a time (`BEGIN IMMEDIATE`)
  on one host, and that is the only ordering mechanism verified here.

## 10. Release decisions with Antony (C-17)

Antony asked for "an agreed transaction that binds the current authority and exact response bytes to a
durable release ID, plus recovery and delayed-dispatch tests". His `Session.seal` in `tide/team.py`:

- checks that the fence equals the stamp and that `pin.fence(task)` holds, inside `ledger._write()`;
- returns a bool;
- keeps no durable record.

`tide/release.py` is the storage side of C-17. It does not replace his code. On 15 December 2026 Antony
reviewed the eight rows against `241cc71`:

- **Approved:** rows 5 and 6.
- **Amended:** rows 1–4, 7 and 8.

The amendments are implemented in `b603c86` (migration 0007, `tests/test_release.py`, 16 new tests). The
joint A3 parts in the last column are still open.

| # | Decision | Antony (15 Dec) | Implemented in `b603c86` | Still open (A3 or joint) |
|---|---|---|---|---|
| 1 | Ordering mechanism | Amend: `BEGIN IMMEDIATE` to start with. Every policy publisher joins the same order, with consistent lock acquisition; no resolver-only policy transition | Every ledger policy publisher writes under the seal's lock: `apply_policy_change`, `publish_permission_snapshot`, `rotate_policy_lineage`. A test per publisher shows it commits strictly before or after the seal. Lock order: ledger writer lock first, then the resolver lock inside `authority_check`. A resolver that moves policy without the ledger is refused at seal (`authority_epoch`) | His resolver must publish every policy transition through the ledger, and must never take the ledger lock while holding its own |
| 2 | Lineage and restore | Amend: an independent durable policy authority lineage. Restore invalidates pins, evidence and pending releases even when epochs match | `policy_authority` table, separate from the data lineage. Restore rotates both. `Maintenance.rotate_policy_lineage` rotates it alone, in one unit: advances every policy epoch, dirties evidence, voids releases (`policy_lineage`). A pin naming another policy lineage is refused, tested with equal epochs after a restore | `PinnedRead` should carry the policy lineage (`Authority.policy_lineage`). `Fence` is unchanged because `team.py` compares it; stale fences are still caught because a policy-only rotation advances the policy epoch |
| 3 | Linearization point | Amend: `PinnedRead.fence` inside the seal, if the authority stays valid through the commit. Seal and dispatch authorization are separate decisions | `authority_check` is the last step before the insert, under the writer lock that every policy publisher waits for (row 1), so it holds through the commit. `claim` makes a separate dispatch decision and records its time and policy epoch | Holds only if his resolver keeps row 1 |
| 4 | Durable authority record | Amend: persist tenant, principal, effective scope, policy authority lineage, committed policy epoch and applicable ACL certification. Resolver generation is metadata. Recovery must reconstruct the binding | All are persisted. Identity excludes the resolver generation (stored as `resolver_generation`). ACL certification is the identity of the tenant's committed ACL observations. `recover` hands `release.authority`, rebuilt from the record, to the caller. A tampered record voids as `integrity`; a pre-0007 row voids as `authority_unbound` | Which ACL observations make coverage complete ("applicable") is his judgment. His adapter resolves `release.authority` on recovery |
| 5 | Policy change during delayed dispatch | **Approve**: keep tenant-wide policy-epoch invalidation | Unchanged | Per-principal generation, separately |
| 6 | Crash recovery and redelivery | **Approve**: discard by default; redelivery off in production unless a receiver-deduplication protocol is approved | Unchanged default. `recover(redeliver=True)` now raises unless the store is built with `allow_redelivery=True` | — |
| 7 | Cross-worker concurrency | Amend: durable exclusive dispatch claims and multiprocess verification. `begin_dispatch` could return the payload again for a release already dispatching | Bug reproduced on `241cc71` and fixed. `claim` moves sealed to dispatching for exactly one worker and returns a token that `complete` requires; a dispatching release can never be claimed again. Eight OS processes on one ledger: one dispatch, seven refused (`claimed`), one send. `recover(min_claim_age_seconds=...)` leaves live claims alone | Verified for processes on one host sharing one SQLite file, not across hosts. Joint regression with his adapter |
| 8 | Release ID and API response | Amend: deterministic decision keys and attempt IDs. Retries must not bypass eligibility or count as renewed authorization. Public responses hide void reasons and authority | Keys and attempts kept. Every seal re-runs all checks; an existing release comes back unchanged, deadline not extended. `Release.public()` returns only the id and `pending`, `delivered` or `withdrawn`. `ReleaseRefused.reason` is internal | His API route must return `public()` only |
| + | Delayed-dispatch validation (his extra point) | Cover relevant data, coverage, mapping and temporal changes, or require certified equivalence | Opt-in `seal(..., evidence_key=k)` binds the release to its A2 evidence. Dispatch voids (`evidence_changed`) unless that entry is still reusable: READY, same lineage and generations, not expired. An unrelated change does not void it. The default stays "exact at its sealed point" | Which templates and routes must bind evidence. Production A1 evidence keys |

**Interface.** Antony will use `ReleaseStore.seal(..., authority_check=lambda: session.pin.fence(task))`.
The callback stays local and non-blocking: no nested ledger write (do not call `session.seal`, which
deadlocks) and no network I/O. To bind his pin fully, pass
`Authority(tenant, principal, policy_epoch, generation, scope, policy_lineage=...)`. Dispatch through
`dispatch()` or `claim()` and `complete()`.

## 11. Differential experiment (6,400 states)

Full write-up: [experiment-6400-differential.md](experiment-6400-differential.md).

The setup is 20 seeds × 80 steps × 4 membership keys, with B0 and Alen's oracle evaluating the same
committed ledger state at every step. The previously reported numbers (6,260 agreements and 140 P-14
splits) were reproduced exactly from `fc3e2c4` with oracle `0fb7b36`.

| Code under test | Oracle | Agree (exact / insufficient) | P-14 splits | Other disagreements | A2 + B0 missed invalidations |
|---|---|---|---|---|---|
| `fc3e2c4` (before closure) | `0fb7b36` and D4.3 | 6,260 (2,214 / 4,046) | 140 | 0 | 0 |
| `64a7fcf` (closure) | D4.3 | 6,312 (1,186 / 5,126) | 88 | 0 | 0 |

Every disagreement is the P-14 counterclaim: B0 returns `exact` and the oracle returns `insufficient_data`.
The frontier makes more states insufficient, so there are fewer exact answers and fewer P-14 splits. No new
class of disagreement appeared. E3 (A2 with the oracle as evaluator) has 4 misses with targeted guards and
0 with full or witness-scoped guards. All 4 are P-14 states in which fresh B0 still equals the cached
answer (`bench/classify_e3_misses.py`). P-14 is preserved, not resolved.

Alen reproduced all three runs independently: outputs are identical after removing `config`, and E2 and E3
match. He traced each of the four E3 misses to a new project-100 row of an issue whose project-200 row stays
open; only `issue.*` matches it.

## 12. Test summary

Commands, from `tide-research` with the repository venv (Windows 11, CPython 3.13.1):

```
python -m pytest -q -rs -p no:cacheprovider tests                # default suite
python verify_team.py                                             # strict AT01 lanes, then the independent oracle suite
python bench/cross_check_oracle.py --seeds 20 --steps 80 --out bench/results-oracle-crosscheck-closure.json
```

| Run (code `64a7fcf`) | Result |
|---|---|
| Default suite | 289 passed, 5 skipped (four AT01 lanes without env vars; live Neo4j without driver), 52 s |
| Strict AT01 (`verify_team.py` stage 1: `tests` with all four AT01 lanes, `--import-mode=importlib`) | 293 passed, 1 skipped (live Neo4j without driver), 63 s |
| Independent oracle suite (`verify_team.py` stage 2) | On the CRLF checkout: 3,240 passed, 1 failed (`test_frozen_at01_fixture_files_are_unmodified`, see the note below). On an LF export of the same fixtures from `64a7fcf`: **3,241 passed** |
| Live Neo4j (opt-in, throwaway `neo4j:5` container, Neo4j 5.26.35, driver 6.4.1) | 4 passed. Run before the file was committed in `c428701`, with the same file content and the same `tide/` code as `64a7fcf` |
| Differential experiment | §11, 0 non-P-14 disagreements, 0 A2+B0 missed invalidations |
| CI equivalent (`.github/workflows/tide.yml` runs `python verify_team.py` on Ubuntu, Python 3.12, on every push) | Same steps in a throwaway `python:3.12-slim` container (CPython 3.12.16) on an LF `git archive` of `64a7fcf`: strict AT01 293 passed, 1 skipped; independent oracle **3,241 passed**; exit 0 |
| After Antony's C-17 amendments (code `b603c86`) | Default suite 305 passed, 5 skipped (same skips). Strict AT01 309 passed, 1 skipped. Same CI steps in a throwaway `python:3.12-slim` container on an LF archive of `b603c86`: strict AT01 309 passed, 1 skipped; independent oracle **3,241 passed**; `verify_team.py` exit 0 |

Classification. Each test is counted once, by its strongest external dependency.

| Class | Files (tests) | Notes |
|---|---|---|
| Unit, in memory | `test_issue_fixtures` (36), `test_issue_properties` (20), `test_service_owners` (32), `test_adapter_contracts` (18), `test_secure_resolver` (8), `test_team_integrity` (1) | `test_secure_resolver` uses `unittest.mock.patch` (Antony's) |
| Integration, real SQLite ledger | `test_ledger_store` (17), `test_maintenance_a2` (25), `test_certification_vt` (14), `test_closure_a2` (24), `test_release` (31), `test_graph` (13), `test_ops` (4) | Real files, real transactions, synthetic data. `test_closure_a2`'s three Jira tests use a fake HTTP transport. One `test_release` test runs eight worker processes (`release_claim_probe.py`) |
| Fake external system | `test_connectors` (19): fake HTTP; `test_projection` (12): recording Neo4j driver | **Not** real integration with Jira, GitHub or Neo4j |
| Real Neo4j | `test_projection_neo4j_live` (2 tests, 4 cases) | Opt-in; skipped in the default run |
| Oracle subprocess (`python -I`) | `test_a1_reference_compat` (2), `test_policy_replay_v2` (4), `test_team_differential` (14), `test_closure_controls` (5) | Real independent code, not imported |
| AT01 lanes | `test_at01_integration` (10) | Four lanes skipped unless strict env vars are set; all run in `verify_team.py` |
| Real PostgreSQL | none | The tide ledger is SQLite only. The SQL connector takes an injected query function. Not applicable rather than blocked |
| Blocked | Live Jira and GitHub APIs | No sandbox credentials |

Existing tests: none was deleted, skipped or weakened. One release test now passes `redeliver=True` because
the default changed (§10, row 6); its assertions are unchanged, and a new test covers the new default.
Two failures during development were test-input bugs, fixed in the tests:

- a reused version id that the ledger correctly rejected (L1);
- reconciliation ids that collided across rounds in the live Neo4j harness.

No product behaviour was changed to make a test pass. One naming choice follows an existing test: restore voids
releases with reason `lineage`, which `test_restore_rotates_lineage_and_voids_open_releases` already expects,
rather than a new `restore` reason.

Environment note: `verify_team.py`'s independent stage hashes the frozen AT01 fixture files. With
`core.autocrlf=true` the checkout has CRLF line endings, so `test_frozen_at01_fixture_files_are_unmodified`
reports a different SHA-256 for `at01-replay-v1.json`, a file this branch does not touch. On an LF export
(`git -c core.autocrlf=false archive`), and in the Linux container, the suite passes; see the results above. Repository settings and files
were left as they are. Alen recommends keeping the frozen bytes and the strict hash. A `-text` attribute
for the affected fixture paths, followed by a one-time re-checkout of existing Windows clones, needs team
agreement first because `.gitattributes` is shared.

## 13. Blockers and open decisions

1. **P-14 (Abhishikth, Alen, Antony, Arnold).** Interpretation A (B0, exact) versus B (oracle,
   `insufficient_data`). Not unanimous. Both regressions are kept, and the differential still shows 88 splits.
2. **C-09 (Alen).** Alen recommends keeping all four provisional guards, `issue.*` included, until P-14 is
   formally resolved and targeted-guard completeness is shown against the approved semantics. That matches
   what this branch does. The three-key optimization in `test_closure_controls.py` remains experimental.
3. **Production A1 (Alen).** Absent. The three incompatibilities in §4 need joint decisions by Alen,
   Abhishikth, Antony and Arnold before the production interface is built:
   - partition identity and certificate shape for `required_partitions`;
   - the source-dependency structure and its invalidation triggers;
   - evidence identity and the C-14 canonical key.

   *Update (21 December 2026):* my owner decisions on Alen's A1-M0 r2 package are in
   `docs/a1-m0-r2-decisions-arnold.md`. R-2, R-4 (amended) and S-1 (amended) are implemented; Q-C1 partition
   identity remains open.
4. **C-17 (Antony).** Rows 5 and 6 approved; the amendments to rows 1–4, 7 and 8 are implemented on the
   storage side (§10). Open: his A3 adapter, the joint regression suite, and workers on more than one host.
5. **Registry v1.** VT certificates and the frontier follow the handoff's certification conditions.
   Mapping authority is not yet part of the certificate, and the template/version binding is implicit in the
   relation.
6. **Graph reader.** *Resolved (21 December 2026):* `tide/graph.py` now applies the move frontier exactly as
   `ReadView.certify` does; a randomized test checks that both agree at every epoch.
7. **Adapters without `locate`.** *Resolved (21 December 2026):* GitHub and ownership implement `locate`, and
   every adapter takes an attested `history_since`; without one, certificates start at the continuous
   observation period. Behaviour change: a Jira or GitHub 404 for a vanished issue no longer deletes it (the
   documented 404 is ambiguous); the scope stays uncertified until an operator resolves it, or until a signed
   Jira deletion webhook or a GitHub 410 confirms it. See `docs/phase2-ingestion-acceptance-arnold.md`.
8. **Multiple hosts.** Dispatch claims are verified across processes on one host sharing one SQLite file.
   Workers on several hosts need a networked ledger, which is not built.
9. **Live source APIs.** Jira and GitHub have only been exercised against fake transports.
