# A1-M0 r2 · Arnold's owner decisions

| | |
|---|---|
| Package reviewed | Alen, `feature/alen-production-a1` at `32b7b686864a2c889c3bd6d6a91c9eaa1511cb09`, `tide-research/docs/a1-m0-r2-review/` (r2 proposal `07`, requests `09`) |
| Decided on | `phase-2-arnold`, 21 December 2026, against the code in this branch |
| Scope | Only rows that name Arnold as an approving owner. Rows owned only by others are listed at the end and not decided here |

A row is decided only when every named owner has replied. My reply below moves only my part of each row.
Every **AMEND** gives one distinguishing case, as `09` asks. Where the A2 side is already implemented
on this branch, the evidence is named. None of this enables installation, narrows a C-09 guard or decides
P-14.

## Summary

| ID | Co-owners | Decision | One line |
|---|---|---|---|
| A-1 | all four | **APPROVE** | A1 is pure. Reads, the fence and install stay with the orchestrator and A2 |
| K-1 | all four | **APPROVE** | One key function and codec for A1 and A3, convergence points C1–C7 |
| K-1a | all four | **APPROVE** | Shared neutral module, maintained by the key/codec owner (Abhishikth); vectors run by A1, A3 and A2 |
| K-1h | all four | **APPROVE**, conditional | Ratified for any K-1 outcome that meets the four A2 conditions below |
| K-1d | Antony | **AMEND** | Keep ACL publisher and upstream lineage in the key until rotation on change is enforced |
| N-1 | Antony | **AMEND** | Per-ledger lineage minted by A2; rotation triggers listed; Q-L1 to Q-L3 answered |
| R-1 | Abhishikth | **APPROVE** | One metadata column plus digest, verified on read |
| R-2 | — | **APPROVE**, implemented | `install` and `evict` compare the full `canonical_key` (Q-E1: yes) |
| R-3 | — | **APPROVE** | Witness slot labels are opaque to A2 |
| R-4 | — | **AMEND**, implemented | `compile_epoch` is the evaluated known epoch; install refuses one below the fence data epoch |
| R-5 | Abhishikth | **AMEND** | Q-C1 to Q-C5 answered; source-qualified partitions required before installation |
| R-6 | — | **AMEND** | Neither field joins the `Fence`. Schema is in the key; compiler revision is checked at reuse |
| R-7 | — | **APPROVE** | Measure retained bytes (A4 work) |
| R-8 | — | **AMEND**, implemented | VT certificates also start no earlier than the continuous observation period; freshness kept separately |
| R-9 | — | **APPROVE** | Canonical spelling `(relation, *, *)`; A2 matches any `*` value as a relation wildcard |
| S-1 | Antony | **AMEND**, implemented | Sources are verified against record dependencies, not indexed separately (Q-S1 to Q-S4) |
| A-9 | all four | **APPROVE** | Structural check only. It does not resolve P-14 |
| A-11 | Abhishikth | **APPROVE** | Proxy limits in process, measured peak; A2 keeps `max_evidence_bytes` |
| J-1 | all four | **APPROVE**, with additions | Add the connector-driven lifecycle cases and the stale-install race |
| J-2 | all four | **APPROVE** | Keep all four provisional guards, `issue.*` included |
| J-3 | all four | **APPROVE**, with additions | Installation stays disabled; two A2 conditions added to §11 |

## Decisions

### A-1 · A1 boundary: APPROVE

A1 neither reads, transacts nor installs. On the A2 side this matches the code: `Maintenance.install(fence, draft)`
is the only writer of evidence, and it rechecks the fence inside its own `BEGIN IMMEDIATE`. The orchestrator
reads the view and fence (`SqliteIssueSnapshotReader.snapshot_and_fence`), calls A1, then calls install. One
condition follows from R-4: the orchestrator passes the known epoch it actually evaluated as `compile_epoch`.

### K-1 · one shared key: APPROVE

I approve the convergence proposal C1–C7 (§5.4). A2's only needs are already met or covered:
- the key is an opaque string, compared by full equality (R-2, implemented);
- `evidence_id` is an index only (Q-E1);
- the key carries the data lineage and the policy authority lineage, so evidence from another lineage is
  never found, even before A2's own lineage checks.

The field set (A-2, K-1b, K-1c) and representation (K-1e, K-1f, K-1g) are not mine to decide.

### K-1a · where it lives: APPROVE

One neutral module, for example `tide/evidence_key.py`. It imports neither A3 internals nor the oracle and is
maintained by the owner of the key and codec rows (Abhishikth, per A-3, A-4 and A-10). Its vectors run in A1's,
A3's and A2's suites. The A2 part is one test: install and lookup round-trip every vector key byte for byte.

### K-1h · ratification: APPROVE, conditional

My ratification holds for any K-1 outcome that satisfies all four:
1. full-string equality, with no truncated digest as identity;
2. `data_lineage` and the policy authority lineage both in the key;
3. no field that changes with the data epoch or the generations. Those stay fence- and reuse-checked;
   otherwise every write would re-key all evidence;
4. fixed vectors shared by all suites.

If a later K-1 change breaks one of these, my ratification lapses for that change.

### K-1d · ACL publisher and upstream lineage: AMEND (with Antony)

**Amendment.** Keep `publisher` and `lineage` (as in `a3-fixed-1`) in the key until a publisher or
upstream-lineage change is shown to rotate the policy authority lineage in the same writer transaction. After
that they are redundant but harmless. Remove them only by a recorded decision.

**Distinguishing case.** The ACL publisher changes from P1 to P2 while the policy epoch continues, n then n+1,
with no restore. Today `rotate_policy_lineage` runs only on restore or on an explicit operator call, so the
policy lineage does not change. A key without the publisher would find P1-era evidence after the change, and
only the epoch check would stop it. With the publisher in the key, the evidence is simply not found.

### N-1 · authority lineage: AMEND (with Antony)

**Form: approved.** An opaque string `policy:<uuid4 hex>`, minted by A2 inside the policy writer transaction
(migration 0007, `policy_authority`). It is stored with the policy epochs and read on the caller's
transaction (`store.policy_lineage(conn)`).

**Amendment, rotation triggers.** The lineage rotates in one writer transaction, advancing every tenant's
policy epoch, dirtying READY evidence and voiding releases that were not dispatched:
1. on ledger restore (`ops.restore`, implemented);
2. when the policy authority is restored or re-bootstrapped without a ledger restore
   (`Maintenance.rotate_policy_lineage`, implemented; operator-initiated);
3. **added:** on an ACL publication whose publisher or upstream lineage differs from the stored one. Until 3
   is implemented on the publication path (`publish_permission_snapshot` on A2's side, `certified_acl` on
   Antony's), K-1d keeps those fields in the key.

**Distinguishing case.** The publisher changes as in K-1d. Under the recommendation as worded ("any
non-continuous publication"), it is ambiguous whether this rotates. Under the amendment it does.

**Q-L1, scope.** Per ledger, as implemented (`singleton = 1`). The ledger is the deployment unit, and a broken
authority history is rare and must fail safe. The cost: one tenant's rotation makes every tenant's evidence
unreachable. This is broad but sound, and `rotate_policy_lineage` voids and dirties only work that was not yet
dispatched. If Antony's ACL publishers become per tenant, a per-tenant lineage (a `tenant` column, rotated
per tenant) must be decided before installation is enabled.

**Q-L2, minting and triggers.** A2 mints it. Triggers as listed above.

**Q-L3, integration.** Migrations 0006, 0007 and now 0008 are on `phase-2-arnold`. They reach
`phase-2-integration` only with team approval; I will not merge them alone. The singleton is the intended
contract for v1. Migration stems are unique, so Antony's `0006_release_binding.sql` composes with them in
filename order.

### R-1 · metadata storage: APPROVE (with Abhishikth)

One `metadata` column of canonical JSON plus `metadata_digest`, verified on read. `reusable` also checks
lineage (implemented), expiry (implemented, `at=`) and compiler revision (see R-6). This is a schema change
for when installation is enabled; it is not implemented now. Until then, `EvidenceDraft` carries what A2
enforces: `coverage`, `expires_at` and now `sources` (S-1).

### R-2 · key equality on install and evict: APPROVE, implemented

**Q-E1: yes.** `evidence_id` is an index only. `install` reads the slot's `canonical_key` inside the writer
transaction and raises `LedgerIntegrityError` if it holds another key, before deleting anything. `evict`
deletes only `WHERE evidence_id = ? AND canonical_key = ?`. Evidence:
`test_install_and_evict_compare_the_full_canonical_key` forces a collision and shows the first entry intact.

### R-3 · witness slots: APPROVE

A2 stores `(row_id, witness_id, FactReference)` as given, atomically with the entry. It interprets only the
`FactReference`, which must name a stored version. The `row_id` and `witness_id` labels of §4.1 are opaque to A2.

### R-4 · `compile_epoch`: AMEND, implemented

**Amendment.** `compile_epoch` is the known epoch of the point A1 actually evaluated. `install` returns
`stale` if it is below the fence's data epoch. The existing tests that pass `fence.data_epoch` are unaffected.

**Distinguishing case.** The orchestrator reads head 10. A commit at 11 lands, then the read view opens. The
snapshot is at 10, but the fence read inside the view carries data epoch 11. Under the recommendation
(`compile_epoch = fence.data_epoch = 11`), the epoch-10 answer installs under an epoch-11 fence, and a
latest-mode reuse would serve a stale answer. Under the amendment, install returns `stale`.

The race was found by the strict AT01 run of `test_lifecycle_a2.py` (concurrent ingestion) before the fix. It
is now covered deterministically by `test_install_refuses_an_answer_evaluated_before_the_fence_data_epoch`.
Cost: a fixed historical known epoch below the data epoch is not installable. Those answers never change and
can be recomputed; caching them would be a separate decision.

### R-5 · coverage for the reader's universe: AMEND (with Abhishikth)

**Q-C1, partition identity: yes, required before installation; not implemented.**
- `coverage_dependencies` and `scope_partitions` are keyed `(tenant, relation, partition_key)`. As Alen
  found, `<unscoped>` and `*` are not source-qualified.
- It is worse than finding 1: the GitHub adapter registers `resolves/*`, `commit_with_author/*` and `author/*`
  per repository scope, so a second repository in the same tenant cannot be registered at all.
- **Proposal:** source-qualified partition keys, of the form `<source_instance>|<partition>` for `<unscoped>`
  and `*`, and, for GitHub relation-wide partitions, a per-repository key (`resolves` and `commit_with_author`
  by repository token; `author` per instance).
- This needs the template registry's partition definitions (Abhishikth) and a reader change. It is listed as
  an unresolved contract.

**Q-C2, certificate identity.** The view already exposes it: `ReadView.certification(relation, key, point)`
returns every certificate relied on, with its source instance, scope, generation, watermark and VT interval,
plus the frontier partitions. `coverage_ref` should be exactly that list. It is metadata (R-1), checked at
reuse through the coverage generation and coverage dependencies; it is not part of the key.

**Q-C3, who computes.** A2 supplies the frontier, A1 records it, and A2 verifies at install that the recorded
coverage equals its own certification at the fence. A1 may still check that its template's required
categories are a subset.

**Q-C4, unregistered partitions.**
- The move frontier certifies a partition only if every partition of the same relation and source instance
  registered by `known_epoch` is certified. That covers M3 and M4 when a scope registers `<unscoped>`, and M5
  for every registered project.
- A partition that no scope registers is not covered, and a move into it is undetectable.
- **Added condition:** before installation, each source instance's registered partition set must be shown
  complete (project discovery, or a relation-wide certificate for the instance).

**Q-C5, interpretation B.** For registered partitions the frontier already requires every other project of the
instance to be certified, so M6 is covered for them under B without new certificates. P-14 itself stays open.

**Distinguishing case for the amendment.** Two connectors, Jira and GitHub, in one tenant, each with
project-less rows. Under the recommendation's partition key, the second `<unscoped>` registration fails, or
one scope's certificate stands for both. Under the amendment, each instance certifies its own.

### R-6 · fence scope: AMEND

**Amendment.** Neither field joins the `Fence`.
- The `Fence` is the vector of ledger heads at read time, compared by Antony's `team.py` and by the release
  seal; values that are not ledger state do not belong in it.
- The key schema is already in the key (K-1g), so a new schema means a new key and the old evidence is never
  found.
- The compiler revision goes in the metadata (R-1); install records it, and `reusable` refuses an entry
  whose revision differs from the deployed compiler's.

**Q-E3:** no, for the fence; yes, as a reuse check.

**Distinguishing case.** Compiler `a1/0.1.0` installs evidence, then `a1/0.2.0` is deployed to fix proof
ordering, with no ledger write in between. Under the recommendation the install fence of *new* entries
differs, but the old READY entry still matches every head and is served unless reuse checks the revision.
Under the amendment `reusable` refuses it.

### R-7 · byte accounting: APPROVE

Measure retained bytes, indexes included, as part of the A4 work. Not implemented. `max_evidence_bytes` keeps
its logical estimate until then.

### R-8 · valid-time certification: AMEND, implemented

**Amendment.** VT certificates (migration 0006) are approved as specified. In addition:
- a certificate issued by connector reconciliation never starts before the scope's continuous observation
  period (`source_scopes.observed_since`, migration 0008), unless the adapter attests `history_since`;
- any gap restarts the period;
- freshness (`scope_freshness`) is versioned separately and does not advance the coverage generation;
  `ReadView.certify_fresh` adds it for callers that need "complete through".

NOW and LATEST stay refused in A1, as r2 says.

**Distinguishing case.** A Jira listing at S0+10d returns an issue whose changelog starts at S0. Under the
recommendation alone, a connector could issue [S0, ∞), inferring history from a current-state listing. Under
the amendment the certificate is [S0+10d, ∞) unless history is attested. Evidence:
`test_a_current_state_listing_certifies_only_from_the_observation_period`.

### R-9 · wildcard vocabulary: APPROVE

The canonical spelling is `(relation, *, *)`, as in §9.4 and `test_closure_controls.py`. A2's matcher treats any
guard whose value is `*` as a relation wildcard whatever its `key_kind`, so a non-canonical spelling still
invalidates correctly. A1 must emit the canonical one, because guards enter the metadata digest.
`test_lifecycle_a2.py` uses the canonical spelling.

### S-1 · source dependencies: AMEND, implemented (with Antony)

**Amendment.** A2 does not index sources separately. A `SourceReference` is part of the immutable fact
version that carries it:
- `content_hash` covers the source and the additional sources;
- L1 refuses rewriting a version.

So any source change is a new fact version, which closes the old one and fires the record dependency on the old
image. `EvidenceDraft.sources` (new, optional) carries A1's `dependencies.sources`. Install verifies that every
listed source is carried by a fact version in the record dependencies or witnesses, and otherwise raises
`LedgerIntegrityError`.

- **Q-S1, trigger:** both. A source version or resource change is a new fact version.
- **Q-S2, index:** merged with record dependencies, verified at install.
- **Q-S3, images:** sources ride on the fact images; old and new images exist for every replacement.
- **Q-S4, absence:** guards. A missing source means a missing fact version, and new matches are guarded.
- **Connector obligation:** a connector that cites an additional source must re-emit the citing fact when
  that source changes. No current connector emits additional sources.

**Worked example and distinguishing case.** Evidence cites source `S@1` of fact `issue-1@1`. The source moves to
version 2, and the connector delivers `issue-1@2`; the record dependency on `issue-1@1` fires (DIRTY, reason
`record`). An evidence draft citing `S@999`, which no dependent version carries, is refused at install. Under
the recommendation it would be indexed and never fire. Evidence:
`test_source_dependencies_are_verified_against_the_dependent_fact_versions`.

### A-9 · structural membership check: APPROVE

A structural check on atoms B0 already placed in an exact result. It accepts and rejects the same inputs under
interpretations A and B, so it does not resolve P-14. A2 is unaffected.

### A-11 · memory bound: APPROVE (with Abhishikth)

Proxy limits in process, with peak memory measured in the benchmark. On the A2 side `max_evidence_bytes` bypasses
oversized evidence as a whole, never partially.

### J-1 · joint replay: APPROVE, with additions

The closure sequence judged at the sealed point, with Antony's gates, as r2 words it. **Additions** from A2:
- connector-driven lifecycle cases (`tests/test_lifecycle_a2.py`): renames, project and repository moves,
  confirmed and ambiguous deletions, mapping changes, historical corrections, an absent join partner that the
  incremental feed cannot see, exact empty results, concurrent ingestion, restore and lineage rotation;
- the stale-install race of R-4.

### J-2 · membership guards: APPROVE

Keep all four provisional guards, `issue.*` included, until P-14 is decided and completeness is shown for the
chosen interpretation. The lifecycle tests install all four. A test-only probe with the targeted guards shows
which targeted guard alone catches each change; that is evidence, not a basis for narrowing.

### J-3 · enabling installation: APPROVE, with additions

Installation stays disabled until the §11 conditions are met. **Added to §11:**
- R-4 as amended, already enforced by install;
- Q-C1 source-qualified partitions, with the registered-universe condition of Q-C4.

## Rows not decided by Arnold

These rows do not name me, or name me only to answer questions. I give no approval on them:
- A-2, A-3, A-4, A-5, A-6, A-7, A-8, A-10;
- K-1b, K-1c, K-1e, K-1f, K-1g;
- N-2, N-3, N-4, N-5.

My factual answers for Antony and Abhishikth are in N-1 (Q-L1 to Q-L3) and R-5 (Q-C1 to Q-C5). P-14 is not an A1
row. A2 is interpretation-neutral, and the frontier note under Q-C5 is information, not a position.

## Unresolved contracts after this reply

1. **Q-C1 partition identity.** Needs the registry partition definitions (Abhishikth), a migration and a reader
   change. It blocks multi-repository GitHub and two connectors with project-less rows in one tenant.
2. **N-1 trigger 3.** Rotation on an ACL publisher or upstream-lineage change, on both publication paths (Arnold
   and Antony).
3. **R-1 metadata column and R-6 compiler-revision reuse check.** Schema work for when installation is enabled.
4. **K-1.** The field set and representation (Abhishikth, Antony).
5. **P-14.** All four owners.
