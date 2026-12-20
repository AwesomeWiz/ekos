# Phase 2 · certified temporal source integration · implementation and acceptance report (Arnold)

| | |
|---|---|
| Branch | `phase-2-arnold`, on top of `fb2bc0a` (the pushed closure). Not merged into `main` or `phase-2-integration` |
| Brief | "Arnold — Phase 2 Certified Temporal Source Integration", WS1 to WS5 and deliverables 1 to 7 |
| Date | 21 December 2026 |

## 1. Deliverables

| # | Deliverable | Where | Status |
|---|---|---|---|
| 1 | Formal A1-M0 r2 owner decisions | `docs/a1-m0-r2-decisions-arnold.md` | Done: an explicit APPROVE or AMEND for each of my 21 rows; rows owned by others listed, not decided |
| 2 | Canonical source identity compatibility specification | `docs/source-identity-compatibility-arnold.md`, `tide/source_identity.py` | Done: translator to `github-source-v1`, pinned by 18 vectors executed from Abhishikth's published module; 9 unresolved decisions listed |
| 3 | Controlled temporal ingestion adapter | `tide/connectors/{core,github,jira,ownership}.py`, migration 0008 | Done for GitHub and Jira (plus ownership), fake transports only |
| 4 | Source coverage certification | `tide/maintenance.py` (`reconcile`, `record_freshness`), `tide/store.py` (`certify_fresh`, `fresh_through`), `tide/graph.py` (frontier) | Done |
| 5 | A2 lifecycle and failure-injection tests | `tests/test_lifecycle_a2.py` (11), `tests/test_ingestion_pilot.py` (16), additions to `test_maintenance_a2.py` and `test_graph.py` | Done |
| 6 | C-17 application integration guide | `docs/c17-integration-guide-arnold.md` | Done, with four coordination items for Antony |
| 7 | This report | | |

## 2. WS3 · ingestion requirements

| Requirement | Mechanism | Evidence (test) |
|---|---|---|
| Initial and incremental sync | `SyncRunner.sync_incremental` (cursor, per-page observation ticket) and `reconcile` (full listing) | `test_connectors.py`, `test_ingestion_pilot.py` |
| Complete old and new events | Every delivery is a full fact image (all versions); A2 computes old and new images; guards match both | `test_a_project_move_dirties_both_projects_through_the_old_and_new_images` |
| Dedupe | Event id = source instance + fact + update marker + draft digest; a duplicate is idempotent and a changed payload under the same id is rejected | `test_apply_is_idempotent_and_rejects_a_changed_payload`, webhook tests |
| Historical corrections | Window replace of effective versions; the old belief stays readable at the old epoch; a rewritten version id is rejected (L1) and decertifies | `test_a_historical_correction_dirties_the_evidence_and_the_old_belief_stays_queryable`, `test_a_snapshot_that_rewrites_a_stored_version_decertifies_instead_of_raising` |
| Deletions and tombstones | Deletion closes every open version; `source_observations` keeps a tombstone that an older upsert cannot override. GitHub 410 = confirmed; Jira and GitHub 404 = ambiguous, so the scope is uncertified until resolved | `test_a_confirmed_deletion_is_a_tombstone_an_older_upsert_cannot_resurrect`, `test_github_vanished_issue_classification` |
| Out-of-order events | An observation ticket is taken before each source read; a delivery read before the stored state is `stale_not_applied`; reconciliation keeps records observed after its listing started | `test_a_slow_refresh_never_overwrites_a_newer_one`, `test_reconciliation_keeps_records_observed_after_its_listing_started` |
| Missed-sync recovery | A sequence gap, rejected snapshot or outage marks a gap (uncertified, never empty); the next reconciliation recovers without a cursor | `test_a_feed_outage_shows_as_staleness_and_recovery_needs_no_cursor` |
| Effective vs observed time | Versions carry `TimeBasis`; observed rows abstain in B0 and are guarded by `@time_basis=observed` | `test_sql_ownership_incremental_reconcile_and_time_basis` |
| Valid-time coverage certification | VT certificates (0006) that start at the scope's continuous observation period unless history is attested; any gap restarts it; move frontier | `test_a_current_state_listing_certifies_only_from_the_observation_period`, `test_an_attested_history_start_is_used_verbatim` |
| Source completeness and freshness | `scope_freshness` (0008), versioned in transaction time, without a coverage-generation bump; `certify_fresh`; not recorded on an uncertified scope | `test_freshness_is_versioned_and_separate_from_certification` |
| Never infer history from a current-state response | As above; an unclassifiable vanished record leaves the scope uncertified | `test_jira_reconciliation_does_not_delete_on_an_ambiguous_404` |
| Native binding | GitHub `verify_binding`: native repository id on every sync; renames followed by redirect within the configured origin only; a recreated repository is refused | `test_github_binding_follows_a_rename_and_refuses_a_recreated_repository`, `test_github_redirects_never_leave_the_configured_api_origin` |

## 3. WS4 · lifecycle and failure injection

Every test starts from source changes, ingests through the connectors, and then checks two things:
- which cached answers are dirtied, and by which guard;
- that every entry `reusable` would still serve equals a fresh B0 evaluation.

All four provisional C-09 guards are installed in every case.

| Case | Result | Test |
|---|---|---|
| Renaming: Jira project key, GitHub repository | No fact, data-epoch or coverage change; evidence stays READY and served | `test_a_jira_project_key_rename_…`, `test_a_github_repository_rename_…` |
| Project move | Both projects dirtied (old image `project_id=100`, new image `project_id=200`); history kept in the old project. A before-move entry is dirtied too, rightly: its witness version split | `test_a_project_move_…` |
| Repository transfer (GitHub 301) | Uncertified until an operator resolves `departed@t`; history before `t` kept, nothing after | `test_a_repository_transfer_…` |
| Source deletion | 410: tombstone and invalidation through the old image. 404: uncertified, never deleted | `test_a_confirmed_source_deletion_…` |
| Mapping change | `publish_mapping`: reuse blocked by the mapping generation without dirtying. B0 abstains where the stored normalization disagrees; reconciliation re-normalizes into new mapping-qualified versions; old answers stay readable at the old epoch | `test_a_mapping_change_blocks_reuse_and_renormalization_writes_new_versions` |
| Historical correction | Dirtied (targeted `project_id=P`); the old belief is readable at its epoch | `test_a_historical_correction_…` |
| Absent join | An exact empty resolver answer is dirtied when the missing commit arrives. A commit dated before the feed cursor is invisible to the incremental feed (GitHub filters commits by commit date) and is found by reconciliation | `test_an_absent_join_partner_arriving_late_dirties_the_empty_answer` |
| Exact empty result | Cached with guards; a new member dirties it; an outage makes it `insufficient_data`, never 0 | `test_an_exact_empty_result_…` |
| Concurrent ingestion | Two runners and two installers race over six rounds, one with a move. Ledger verifies, no double apply, reuse sound after every round | `test_concurrent_ingestion_…` |
| Restore and lineage rotation | After restore, old evidence DIRTY and old fences stale; ingestion resumes from restored cursors. Policy rotation dirties everything; recompilation is served again | `test_restore_resumes_ingestion_…` |

**Reproducible evidence for the generated-state experiments.** Both were rerun on the final code, and both
outputs are byte-identical to the committed results with the `config` member removed:
- the 6,400-state oracle cross-check (`bench/cross_check_oracle.py --seeds 20 --steps 80`, against
  `bench/results-oracle-crosscheck-closure.json`);
- the invalidation-precision benchmark (`bench/bench_invalidation_precision.py`, against
  `bench/results-precision.json`).

Today's A2 changes therefore alter none of the published numbers.

## 4. Behaviour changes

1. **A vanished Jira or GitHub issue is no longer deleted on a 404.** Both providers document 404 as either "not
   found" or "no permission". The scope stays uncertified until confirmation: a GitHub 410, a signed Jira
   `jira:issue_deleted` webhook, or an operator `resolve_vanished(fact_id, "deleted" | "departed", …)`. Two
   existing tests changed accordingly.
2. **Issue version ids carry the mapping revision** (`<start>-<end>~<revision>`, Jira and GitHub issues only).
   Without this, a mapping change could never be re-normalized, because the same id with new content is
   rejected (L1). Existing ledgers re-version their issue facts once, at the next reconciliation.
3. **`install` refuses `compile_epoch < fence.data_epoch`** (R-4 amendment). Callers passing `fence.data_epoch`
   are unaffected. The test stand-ins now pass the evaluated epoch.
4. **R-2:** `install` and `evict` compare the full `canonical_key`.
5. **S-1:** an optional `EvidenceDraft.sources`, verified against the dependent fact versions.
6. **`Maintenance.publish_mapping`** (new): replaces a scope's workflow mapping and advances the mapping
   generation. The closed revision keeps the digest of its closed manifest, because B0's mapping identity
   covers `tx_to`.
7. **`ops.verify`** reports a scope with more than one open mapping revision.
8. **Connector certificates start at the continuous observation period** unless `history_since` is attested.
   The shared test fixtures now attest it explicitly.

## 5. Defects found and fixed during this work

| Defect | How found | Fix |
|---|---|---|
| Stale latest-mode install: head read before the view opened, so the snapshot used the old epoch while the fence carried the new data epoch | Strict AT01 run of the concurrent lifecycle test (one failure, timing-dependent) | Install epoch rule (R-4), plus a deterministic regression test; the concurrent test then passed 20 consecutive repetitions |
| A mapping change could never be re-normalized (version ids independent of the mapping) | Mapping lifecycle test | Mapping-qualified issue version ids |
| Closing a mapping revision broke its stored digest (`LedgerUnavailable`) | Same test | Store the closed manifest's digest |
| `stale_not_applied` violated the `change_events` CHECK constraint | Ingestion tests | Migration 0008 rebuilds the table, copying every row |

## 6. Verification

| Gate | Result |
|---|---|
| Default suite (`pytest tests`) | **359 passed**, 5 skipped (four AT01 lanes without env vars; live Neo4j without driver) |
| Strict AT01, `verify_team.py` stage 1 (all four AT01 lanes, `--import-mode=importlib`) | **363 passed**, 1 skipped (live Neo4j without driver) |
| Independent oracle, stage 2, on this Windows checkout | 3,240 passed, 1 failed: `test_frozen_at01_fixture_files_are_unmodified`. Known and environmental: `core.autocrlf=true` checks the fixtures out with CRLF, and the committed blobs match the frozen hashes. Unchanged since 13 December; r2 §14 records the same |
| Independent oracle, stage 2, with the fixtures exported byte-exact from git (LF) | **3,241 passed** |
| 6,400-state cross-check and precision benchmark | Byte-identical to the committed results (§3) |
| Concurrent lifecycle test, repeated | 20 of 20 passed after the fix |

Not run: a Linux container, live Jira or GitHub APIs, workers on several hosts.

## 7. Constraints kept

- Independent oracle (`tide-oracle/`): not modified.
- Frozen AT01 fixtures: not modified. The working copy is untouched; the LF run used byte-exact exports.
- All four provisional C-09 guards: kept; installed in every lifecycle test.
- No production A1 or A4, no production guarded reuse, no second release implementation, no competing identity
  scheme.
- No merge into `main` or `phase-2-integration`.

## 8. Unresolved contracts (explicit)

| # | Contract | Owners | Blocks |
|---|---|---|---|
| 1 | Q-C1 source-qualified partition identity. Today one GitHub repository per tenant, and one `<unscoped>` owner per tenant | Abhishikth (registry partitions), Arnold (migration, reader) | Multi-repository GitHub, two connectors with project-less rows, installation |
| 2 | Source-instance mapping: TIDE instance id = percent-encoded `connector_id` (proposed); binding equivalence; transfers; account scope; `number-N`; host; Jira schema | Abhishikth, Antony, Arnold | Production identity binding |
| 3 | N-1 trigger 3: policy lineage rotation on an ACL publisher or upstream-lineage change | Antony, Arnold | K-1d simplification |
| 4 | K-1 key field set and representation | Abhishikth, Antony (all four ratify) | A1-M1 |
| 5 | R-1 metadata column, R-6 compiler-revision reuse check | Arnold, Abhishikth | Installation |
| 6 | Public entry points for `durable_fresh` (no private `guarded._*` imports); `recover` wiring; the LATEST seal rule | Antony, Abhishikth | C-17 application integration |
| 7 | P-14 | All four | Guard narrowing |

**Residual risks.**
- A move into a partition that no scope registers is undetectable (Q-C4).
- Source APIs are eventually consistent: a listing can briefly omit a record, which uncertifies but never
  deletes.
- A revert to an earlier state without a new update marker is deduplicated as a repeat event; the next
  reconciliation corrects it.
- GitHub's incremental commit feed filters by commit date, so a late-pushed old commit waits for
  reconciliation (shown by the absent-join test).
