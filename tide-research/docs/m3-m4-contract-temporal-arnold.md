# M3–M4 review boundary: shared contracts, coverage, multi-source temporal, A2, C-17

**Author:** Arnold. **Date:** 2026-12-22.
**Branch:** `feature/arnold-contract-temporal-integration`, created from b53dda8.

**State.** Published with authorization on 2026-12-22. Nothing is merged into `main` or `phase-2-integration`. The published review target
`feature/arnold-document-extraction` (b53dda8) is unchanged.

**Companion document.** Ownership, the contract matrix and the decision requests are in
`docs/m3-a1-m0-ownership-and-contracts-arnold.md`.

**Stopped at the M3–M4 review boundary.**

## 1. Verified repository baseline

Fetched 2026-12-22. No branch moved since the handover audit.

| Branch | Verified SHA |
|---|---|
| `phase-2-arnold` (temporal infrastructure) | 551eeb38844446c53b4a90ba52b356f5d42e0a09 |
| `feature/arnold-document-extraction` | b53dda861addd69ba95ba8a9bae6f2188396bb72 |
| `antony-phase-2` (enterprise ACL) | c9b6117af5ead71fd25396830b5bacd7dc4cea60 |
| `feature/alen-independent-tide-oracle` | 74378ffb45f91ba9e4a52a88b96526e906f4d46f |
| `feature/alen-production-a1` | 32b7b686864a2c889c3bd6d6a91c9eaa1511cb09 |
| `feature/abhishikth-canonical-source-identity` | 5db9798f76c13863cc8790417384bfebe8da1b0e |
| `feature/abhishikth-durable-fresh-integration` | e491d9851e76bbeebb71cf2b910f063789f9d96a |
| `feature/abhishikth-unified-adaptive-intelligence` | 8e13698dc499ea1ee6c157ed16814bd11c08a685 |
| `feature/abhishikth-live-model-intelligence` | 517d18293b951fdf7889d5f446f712f569796647 |
| `phase-2-integration` | 6fbac888da671e3535b29e716212ff568d08255a |

- No separately named multimodal branch is published. The R5 multimodal contracts live in the unified and
  live branches.
- Cross-branch inspection used detached worktrees of 32b7b68, c9b6117 and e491d98 under the session
  scratchpad. `main` and `phase-2-integration` were not touched.

## 5. Q-C1 coverage registry assessment

### Current state, measured on the real ledger

- **Partitions are not source-qualified.** `scope_partitions`, `coverage` and `coverage_dependencies` are
  keyed `(tenant, relation, partition_key)`.
- **A second `<unscoped>` cannot be registered.** A second source instance's `<unscoped>` registration raises.
  So does a second repository's relation-wide partition within one instance.
- **Cross-instance certification (priority finding).** Certificate lookup matches `partition_key IN (key, '*')`
  with no source-instance filter. Source B's complete `ownership/*` certificate makes a service that source A
  never registered read as **complete**, and B0 answers **exact empty**.
  - This is consistent with the current tenant-wide C-05 wording.
  - It is exactly the case Q-C1 must exclude: one fully covered source must not make a multi-source query
    complete.
  - Both behaviours are pinned as characterization tests.
- **What already holds.**
  - The move frontier is per source instance.
  - An incomplete certificate dominates.
  - A certificate is silent outside its valid-time interval.
  - The observation window (0008) bounds connector certificates.

### Dimensions

| Dimension | Status |
|---|---|
| tenant, relation, partition key, transaction visibility, coverage generation | decided (C-02, C-05, C-16) |
| mapping identity | decided for List/Count; its scope in the key is open (K-1c) |
| valid interval, observed-since | implemented on phase-2-arnold; R-8 row unapproved |
| provider, source instance, native scope | proposed (Q-C1), needing Abhishikth's registry partition definitions |
| authority lineage | proposed (N-1) |

### Independently actionable component (deliverable 6)

`tide/coverage_registry.py` is a pure reference module, version `coverage-registry-proposal-v0`. It is
**not wired** into the ledger, the readers or `install`.

**What it fixes:**
- every dimension explicit;
- certificates count only for their own scope;
- missing coverage is never empty;
- an incomplete certificate dominates;
- multi-source completeness requires every partition;
- the valid instant, observation window, mapping and lineage must all match;
- withdrawn certificates are reported;
- reuse requires CERTIFIED *and* an unchanged generation.

**Lifecycle helpers model:**
- rename, which keeps identity;
- transfer, withdrawal and connector replacement, which withdraw and require new certification;
- credential rotation, which changes nothing until a reconciliation reports narrower coverage.

**Tests.** `tests/test_coverage_registry.py` has 23 tests. All the distinguishing cases in the brief are
covered:
- multiple repositories;
- connectors on different and overlapping repositories;
- identical native ids in different instances;
- rename, transfer and withdrawal;
- connector replacement and credential rotation;
- partial, overlapping, missing, certified-empty and stale coverage;
- coverage replacement;
- mapping change;
- authority lineage.

The suite also includes the two ledger characterizations.

**Wiring needs D-4.** That means a migration, a reader filter on source instance, `coverage_dependencies`
qualified by source instance, and registry partition definitions. **Stopped there.**

## 7. Multi-source temporal correctness results

`tests/test_multi_source_temporal.py` has 9 tests. It runs two independently scoped instances (`jira:demo`
and `jira:other`) on the real ledger.

| Case | Result |
|---|---|
| Independent certification: a gap in one instance | the other answers unchanged; the gapped instance gives `insufficient_data` |
| Per-source sequences; late events | late event `late_not_applied`, local to its scope |
| Duplicate delivery; idempotent reconcile replay | `duplicate`, head unchanged |
| Repeated open/closed/open transitions; retroactive correction | answers at earlier known epochs reproduce exactly after the correction |
| Tombstone, then source withdrawal (coverage lost) | other instance unaffected; withdrawal reads as unknown, never empty |
| Out-of-order interleaving across sources | both orders converge to the same answers |
| OBSERVED row of another instance | no effect on the first instance's membership; own-instance uncertainty (P-14 rule) unchanged |
| Identical event id or fact id across instances | **fails closed** (IdempotencyConflict, LedgerIntegrityError). Connectors must namespace (C-11). |
| New version under a colliding fact id | **moves the fact across instances** (characterization). Needs C-02 decision D-5. Not changed. |

B0 exact-query semantics are unchanged. P-14 and P-17 are not touched.

## 8. A2 atomic installation and invalidation assessment

**Existing guarantees** (verified in code and tests):
- the full fence (lineage, data and policy epochs, coverage and mapping generations) is compared inside the
  `BEGIN IMMEDIATE` writer transaction;
- the R-4 compile-epoch rule;
- R-2 full-key equality on install and evict;
- S-1 source verification;
- `reusable` rechecks lineage, generations and expiry.

**Contract-independent change on this branch.** `install` now refuses evidence that **declares a coverage
partition with no complete certificate visible at its compile epoch** (`LedgerIntegrityError`).
- No reading of R-5 or Q-C1 allows uncertified coverage behind reusable evidence.
- The full Q-C3 rule ("recorded coverage equals A2's certification") still waits for R-5.
- Existing callers declare only certified frontiers, so their behaviour is unchanged. The full suites
  confirm this.

**New tests.** `tests/test_a2_races.py` has 13 tests.
- **Stale cases.** Each of these between read and install makes the candidate **stale**, with nothing
  written:
  - a data change during compilation;
  - an unrelated data change;
  - coverage lost, or coverage regained;
  - a mapping change;
  - an authorization change;
  - a policy lineage rotation.
- **Concurrency.** Six concurrent installs of one key leave exactly one complete entry with its postings. Five
  rounds of install racing an invalidating write never leave READY-and-reusable stale evidence.
- **Interruption.** A failure injected after the old postings are deleted rolls the whole unit back. The prior
  entry survives intact, including after a reopen (restart).
- **Coverage refusals.** Undeclared-but-required coverage, and never-registered coverage, are both refused.

**Not claimed:**
- production A1 compatibility, since there is no approved compiler contract;
- multi-host writer ordering;
- automated repair.

## 9. C-17 recovery and public interface assessment

**What is established.**
- One SQLite writer orders seal, claim and recovery.
- The claim commit is the linearization point (Antony, release.py).
- A crash before seal leaves nothing.
- Ambiguous claimed deliveries are voided by `recover(..., min_claim_age_seconds)` and re-evaluated.
- Generic recovery never sends recipient-bound bytes.
- Revocation after a claim cannot recall bytes.

**Not established.**
- Atomicity between the application database (admission) and the ledger (claim). These are distinct
  transactions; a trusted bridge is needed.
- Multi-host writers.
- Receiver acknowledgement at real transport boundaries.

**The application's dependencies on private internals.** The durable fresh integration (e491d98) uses:

| Private dependency | Owner | Proposed supported interface |
|---|---|---|
| `tide.guarded._prepare_fresh`, `_evaluate_fresh`, `_seal_fresh` | Antony | A public `prepare(pinned_read) → Prepared`, `evaluate(prepared) → NativeResult` and `seal(prepared, result) → PendingRelease`, with the same contract: one pinned read, the original native result, and a fresh writer check before sealing. Antony's C-17 review already calls these "internal integration points". |
| `document_access` → `guarded._seal` | Antony | covered by the same public seal |
| `ReleaseStore._now()` (from durable_fresh, guarded, document_access) | Arnold | **`ReleaseStore.now()` added on this branch.** It is a public alias with identical behaviour, plus a test. Antony's extended `release.py` needs the same one-line addition when the copies are reconciled. |

**Coordination items for Antony.**
- Startup and periodic recovery: who calls `recover`, and with what minimum claim age.
- Application-to-ledger revocation synchronization (the bridge).
- Publisher and policy-lineage rotation (D-2; interim: rotate explicitly).
- LATEST: eligibility requires the known epoch to equal the committed head, rechecked at seal and claim.
- The shared authority epoch.

None of these are changed here. Release authorization is not weakened.

## 10. Document extraction review support register

The branch `feature/arnold-document-extraction` is frozen at b53dda8 while the reviews run.

| Area | Reviewer | Prepared position | Action on finding |
|---|---|---|---|
| Canonical document identity | Abhishikth | `DocumentRef.canonical_key` is optional. Revision identity (SHA-256 of bytes) stays separate from resource identity, as Alen's handover also requires. | Adopt his key for `parent_resource` only after his proposal; no competing identity contract |
| Locator compatibility | Abhishikth, Antony | 24/24 text and cell locators pass `document_access.Locator.validate`; table, image and drawing kinds raise `Unsupported` | Wait for Antony's kind extension |
| Coordinates | both | PDF points, top-left, centipoints; normalized and pixel projections | Change only by interface version |
| Immutable revision binding | Antony | stale and withdrawn refused; old locators not in a new revision | — |
| Parent and derivative provenance | Antony | both resources authorized per read; provenance hashes rechecked | — |
| Certified authorization | Antony | store authorizer is a callable; production must be the certified ACL | His contract, not modified |
| Preview and citation | Antony | not implemented; delivery only via `document_access` and C-17 | Wait |
| Extraction limits | Abhishikth | no OCR, no interpretation, ruled tables only | Documented |

## 11. Geometric diagram metadata assessment

**Corpus.** `tests/diagram_corpus.py` generates `diagram-corpus-v0`: architecture, flowchart, crossing
connectors, ambiguous connectors, nested boxes, separate labels, repeated shapes. It is separate from every
frozen fixture. `tests/test_diagram_geometry.py` has 5 tests and measures present behaviour.

| Property | Preserved today? | Library exposes it? |
|---|---|---|
| Line segments (endpoints) | no: counts and region box only | yes (`pts`) |
| Rectangles | count and enclosing box only | yes (box, fill, stroke) |
| Paths and curves (e.g. the diamond) | count only | yes (`pts`, 5 points) |
| Connector endpoints | no | yes, as segment endpoints; attachment must be computed |
| Stroke and fill colour, line width, dash | no | yes |
| Arrowheads | no: two short lines counted as lines | geometry only |
| Shape grouping | coarse: all touching primitives form one region, so boxes, connectors and nested boxes merge; disconnected shapes stay separate (6 of 6 repeated boxes) | — |
| Coordinates | region box per cluster | yes, per primitive |
| Text association | none: labels are separate text blocks | positions available |

**Missing for hybrid geometric-semantic research:**
- per-primitive geometry (points, closed or open, stroke and fill);
- a primitive-level locator under each region;
- candidate arrowhead flags, as geometry only;
- nearest-text candidates by distance, never as an asserted label.

This would be a `document-evidence-v2` change, after Abhishikth states his requirements. No relationship
inference or accuracy claim is made.

## 12. Production A1 implementation readiness plan

**Readiness.** NOT READY. No authorization has been given. The A1-M1 gate (r2 §13) needs decisions from every
named owner on K-1, A-1, A-2, A-3, A-4, A-10, N-1 and N-2.

| Gate row | Recorded |
|---|---|
| A-1 | Arnold and Antony approve |
| K-1 | Arnold and Antony approve; sub-rows amended |
| K-1 sub-rows and A-2/3/4/10 | Abhishikth outstanding |
| N-1 | both amend, trigger 3 differs |
| N-2 | Antony amend |

| Input | Available today | Needed before implementation |
|---|---|---|
| Canonical bound query | `templates.bind_query` | K-1 field set and codec, plus vectors (C7) |
| Certified temporal snapshot | `snapshot_and_fence`, VT certificates, observation window | R-8 approval; Q-C2 `coverage_ref` form |
| Trusted authorization | `CertifiedPin` (Antony branch) | N-1 trigger 3; K-1b scopes plus universe |
| Complete native witnesses, ordered alternatives | B0 result shape | A-5, A-6, A-7, R-3 |
| Source-qualified dependencies | S-1 (fact-carried) | D-1 |
| Coverage requirements | `certification()` frontier | R-5 and Q-C1 (D-4) |
| Mapping versions | `MappingIdentity` | K-1c |
| Compile epoch | R-4 rule implemented | R-4 approval |
| Immutable bundle identity | — | R-1 metadata column, §6.2 |
| Expiry | `expires_at` | R-8; NOW and LATEST refused |
| A2 and C-17 compatibility | install, reuse, release | J-3 and §11 conditions |

**Plan, once authorized:**
1. **A1-M1.** `tide.canonical_key`, pure, with shared vectors.
2. **A1-M2.** Admission and typed refusals.
3. **A1-M3.** Proofs and authorization consistency.
4. **A1-M4.** Guards, dependencies and coverage.
5. **A1-M5.** Limits.
6. **A1-M6.** Expiry. NOW and LATEST stay refused.
7. **A1-M7.** Joint replay.

**Independent acceptance:**
- the oracle differential on every milestone;
- Abhishikth's correctness review;
- Antony's security review;
- adversarial cases written by the reviewers;
- installation stays disabled throughout.

## 13. Independent oracle preservation assessment

- **The tree is unchanged.** `tide-oracle/` is identical across all branches (tree 1167969) and was not
  modified on this branch.
- **Suite.** 3,241 passed under strict `verify_team.py`. No production imports were added.
- **No new oracle fixtures were needed.** The new distinguishing cases are production-side, separately
  versioned:
  - `coverage-registry-proposal-v0`;
  - the multi-source suite;
  - `diagram-corpus-v0`.

  None alters frozen AT01 fixtures or historical expectations.
- **Controls for dual ownership** are in the companion document, §1.3.

## 14. Regression and integrity report

**Environment.** Windows 11; CPython 3.13.1 (`.venv`); pdfplumber 0.11.4 and reportlab 4.2.5 installed.

| Run | Command | Result |
|---|---|---|
| New focused suites (overlapping; part of the full runs below) | `python -m pytest tests/test_a2_races.py tests/test_coverage_registry.py tests/test_multi_source_temporal.py tests/test_diagram_geometry.py` | 13 + 23 + 9 + 5 = 50 passed |
| Full default suite (working tree, CRLF checkout) | `python -m pytest -q` in `tide-research` | **439 passed, 5 skipped**, 0 failed. Previously 389 + 5. |
| Strict `verify_team.py` stage 1: all five strict fresh AT01 lanes, frozen-fixture integrity, document extraction, source identity, temporal, lifecycle, A2, C-17 release tests | LF export of HEAD with the eight changed files overlaid, LF-normalized; `python verify_team.py` | **443 passed, 1 skipped** (Neo4j driver not installed), 0 failed |
| Strict `verify_team.py` stage 2: independent oracle with opt-ins | same run | **3,241 passed** |
| 6,400-state cross-check | `TIDE_ORACLE_PATH=… python bench/cross_check_oracle.py --seeds 20 --steps 80` | E1, E2 and E3 **identical** to `bench/results-oracle-crosscheck-closure.json`. Only the run metadata (commit ids unavailable in an export) and Windows CRLF differ. |

**Notes.**
- No expectation was modified.
- One of my own tests was corrected because it resent an event with a different `observed_at`; the ledger
  correctly refused it.
- Two other test-expectation errors of mine were fixed before the first passing run.
- One infinite loop in the new registry module was found and fixed.

## 15. Exact file inventory (published)

**Modified:**
- `tide-research/tide/maintenance.py` (+7 lines: install refuses uncertified declared coverage)
- `tide-research/tide/release.py` (+7 lines: `ReleaseStore.now()`)

**New:**
- `tide-research/tide/coverage_registry.py`
- `tide-research/tests/test_coverage_registry.py`
- `tide-research/tests/test_multi_source_temporal.py`
- `tide-research/tests/test_a2_races.py`
- `tide-research/tests/diagram_corpus.py`
- `tide-research/tests/test_diagram_geometry.py`
- `tide-research/docs/m3-a1-m0-ownership-and-contracts-arnold.md`
- `tide-research/docs/m3-m4-contract-temporal-arnold.md`

**Also published:** `tide-research/docs/alen-handover-audit-arnold.md` (read-only handover audit), and the decision
package `tide-research/docs/m3-m4-decision-package-arnold.md`.

There are no binaries, databases or secrets. `tide-oracle/`, the frozen fixtures and the benchmark artifacts
are untouched.

## Known correctness limitations (unresolved; not acceptable production behaviour)

The two distinguishing tests below expose **defects in the current ledger**. They are kept, and they pin
today's behaviour only so that the fix is measurable. They are **not** an endorsement. Neither behaviour is
acceptable for production evidence, and both must be fixed before installation or guarded reuse is enabled
for multi-source tenants.

| # | Defect | Test that exposes it | Consequence | Blocked on | Interim mitigation |
|---|---|---|---|---|---|
| L-1 | **Cross-source false certified absence.** One source instance's complete relation-wide certificate (`<relation>/*`) certifies partitions that another source instance never covered. B0 then answers exact empty. | `test_current_ledger_lets_one_instances_relation_wide_certificate_certify_another_instances_partition` | A query can claim completeness, and an empty answer, from a source that never observed the data | Q-C1 (D-4) | Do not register a connector scope with a `*` partition in a tenant that has more than one source instance for that relation. Installation stays disabled. |
| L-2 | **Cross-instance fact takeover.** A second instance reusing another instance's fact id with a new version closes the first instance's open version, and the ledger records it as a move. | `test_characterization_a_new_version_under_a_colliding_fact_id_moves_the_fact_across_instances` | One connector can rewrite another connector's history inside a tenant | C-02 (D-5) | Connectors must namespace fact ids by source instance. The GitHub adapter already does (`github:<instance>:…`). |
| L-3 | A second instance cannot register `<unscoped>`, and a second repository cannot register relation-wide partitions | `test_current_ledger_cannot_register_a_second_instances_unscoped_partition` | Fails closed (an availability limit, not a soundness issue) | Q-C1 (D-4) | — |

The source-qualified registry (`tide/coverage_registry.py`) that would remove L-1 and L-3 is **not connected**
to the authoritative ledger, the readers or `install`. Only tests import it.

**Still disabled:** production A1, guarded A3, A4 and public evidence delivery. `CompiledEvidence.installable`
does not exist on this branch, and nothing here enables installation, guarded release or public serving.

## 16. Remaining blockers

1. **D-4 Q-C1** (Abhishikth and Arnold). Blocks the ledger wiring of source-qualified coverage. This is the
   priority, because of the cross-instance false-complete finding.
2. **D-5 C-02 fact identity across instances.**
3. **D-1 S-1, D-2 N-1 trigger 3, D-3 R-6** (Arnold and Antony).
4. **Abhishikth's K-1 identity rows**, which gate A1-M1.
5. **D-7 reassignment approval.** Required before Arnold edits r3 or implements K-1a.
6. **Antony's public `guarded` prepare/evaluate/seal interface**, and the application-to-ledger bridge.
7. **P-14 and P-17.**
8. **Production A1 authorization.**

## 17. GO/NO-GO

| Decision | Verdict |
|---|---|
| Submit ownership reassignment and decision requests for review | **GO** (decision package published) |
| Commit and push this branch | **Done**, with authorization (2026-12-22) |
| Wire source-qualified coverage into the ledger | **NO-GO** until D-4 |
| Refuse cross-instance fact supersession | **NO-GO** until D-5 |
| Keep the install refusal of uncertified declared coverage | **GO** (contract-independent), subject to review |
| Production A1 implementation | **NO-GO**: gate rows open; no authorization |
| Guarded A3, A4, public production evidence delivery | **NO-GO** |
| C-09 guard narrowing | **NO-GO**: all four guards preserved |
| Change `feature/arnold-document-extraction` during review | **NO-GO**: frozen at b53dda8 |
| Diagram metadata extension (document-evidence-v2) | **NO-GO** until Abhishikth's requirements |

## Coordination messages

### To Abhishikth

Hi Abhishikth. Four things for you from my M3–M4 work. Everything is uncommitted on
`feature/arnold-contract-temporal-integration` until I get the go-ahead.

1. **Q-C1 is now the priority.** On today's ledger, another source instance's complete relation-wide
   certificate (`ownership/*`) makes a partition the first source never certified read as complete, and B0
   answers exact empty. A test reproduces it.
   - I wrote a reference coverage registry (`tide/coverage_registry.py`, proposal v0) with partitions keyed by
     tenant, provider, source instance, native scope, relation and key. It has 23 tests.
   - It is not wired into the ledger, because the partition definitions are yours.
   - Can you confirm or amend the dimensions (D-4) and say how `github-source-v1` keys map onto the source
     instance and native scope?
2. **Fact identity across instances (D-5).** A second instance can supersede another instance's fact by
   reusing its fact id, and the ledger treats it as a move. I propose source-instance-qualified fact identity
   with cross-instance supersession refused. That is a C-02 decision with you.
3. **Your K-1 rows are all outstanding:** K-1b, c, e, f, g, plus A-2, 3, 4 and 10. Antony's amendments are the
   current reference text. They gate A1-M1.
4. **Reassignment (D-7).** I propose to maintain Alen's oracle work and author r3. Every oracle change would
   need your correctness approval, and every compiler milestone your review. Please approve or amend §1.2–1.3.

Also: the document extraction branch stays frozen at b53dda8 for your review. The diagram corpus
(`diagram-corpus-v0`) is ready if you want geometry fixtures for the hybrid research. Tell me which geometric
metadata you need, and I'll scope `document-evidence-v2`.

### To Antony

Hi Antony. M3–M4 items for you. It's all uncommitted until approved.

1. **Three places where our recorded positions differ:**
   - **S-1 (D-1):** your separately indexed source union versus my fact-carried sources. I can amend toward
     the index if ACL-resource changes go through it.
   - **N-1 trigger 3 (D-2):** automatic rotation on publisher change versus your explicit rotation. The
     interim explicit-rotation rule stands.
   - **R-6 (D-3):** compiler revision in the fence versus a reuse check. We may want both.
2. **K-1a.** Your amendment names Alen as the implementer of `tide.canonical_key`. I propose to take that on,
   with Abhishikth reviewing the codec, if you and Alen agree.
3. **C-17 public interface.** Abhishikth's durable fresh path imports `guarded._prepare_fresh`,
   `_evaluate_fresh` and `_seal_fresh`, and several modules call `ReleaseStore._now()`.
   - I added `ReleaseStore.now()`, a public alias with identical behaviour, on my branch. Your extended
     `release.py` would need the same one line.
   - Would you expose public prepare, evaluate and seal with the contract your review describes?
   - Open questions: startup and periodic `recover` ownership, and the application-to-ledger revocation bridge.
4. **A2 change for your security review.** `install` now refuses evidence that declares a coverage partition
   with no complete certificate at its compile epoch. This is contract-independent. Race tests cover data,
   coverage, mapping, authorization and lineage changes, concurrent installs and invalidation, interrupted
   install and restart.

Nothing in your authorization contracts or `document_access` was modified. The document extraction branch
stays frozen for your review.
