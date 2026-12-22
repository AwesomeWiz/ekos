# Decision package: source-qualified coverage, identity isolation, K-1, S-1, N-1, R-6 and A1 blockers

**Prepared by:** Arnold. **Date:** 2026-12-22. **For:** Abhishikth, Antony and Alen.

**Status.** Every item is **UNRESOLVED**. This package proposes and does not decide. Nothing is approved on
anyone's behalf.

**How to reply.** Write **approve**, or **amend** with one distinguishing case. A decision closes only when
every named owner has replied.

**Quoted sources**
- **r2:** A1-M0 r2 proposal, `feature/alen-production-a1` at 32b7b68, file 07.
- **TC:** `docs/team-contracts-v1.md`.
- **SCC:** `docs/shared-contract-closure.md`.
- **Arnold:** `docs/a1-m0-r2-decisions-arnold.md`.
- **Antony:** `docs/enterprise-acl/a1-decisions.md` on `antony-phase-2`.

**Evidence and tests** are on `feature/arnold-contract-temporal-integration`.

## Summary

| # | Decision | Owners | Blocks | Recorded positions |
|---|---|---|---|---|
| D-4 | Q-C1 source-qualified coverage | Abhishikth, Arnold | installation for multi-source tenants; A1-M4 | Arnold AMEND (proposal); Antony defers; Abhishikth — |
| D-5 | C-02 cross-instance identity isolation | Arnold, Abhishikth | installation; connector onboarding | none |
| D-6 | The nine K-1 identity decisions | per row (below) | A1-M1 | Arnold and Antony partial; Abhishikth — |
| D-1 | S-1 source dependency tracking | Arnold, Antony | A1-M4, installation | Arnold AMEND (fact-carried); Antony AMEND (indexed) |
| D-2 | N-1 publisher lineage rotation | Antony, Arnold | A1-M1 (key field) | both AMEND; trigger 3 differs |
| D-3 | R-6 compiler version validation | Arnold (r2), Antony via J-3 | installation | Arnold AMEND; Antony's J-3 wording |
| D-9 | Other production A1 blockers | various | A1-M1…M7, installation | see §7 |

## 1. D-4 · Q-C1 source-qualified coverage

### Existing wording

- **TC, C-05:** "CoverageClaim by relation/key and TT, incomplete dominates."
- **r2 §15.1, Q-C1:** "Will `coverage_dependencies` and `EvidenceDraft.coverage` carry the source instance, so
  that the `<unscoped>` and `*` partitions of two connectors are distinct (§9.7, finding 1)? Information
  needed: the partition key format."
- **SCC, registry v1 (proposed, not approved):** "Each certificate binds source instance, tenant,
  template/version, partition and join frontier, VT interval, TT watermark, lifecycle completeness, mapping
  authority and reconciliation generation."

### Defect L-1 (current behaviour, not acceptable for production)

Partitions are keyed `(tenant, relation, partition_key)`. A complete `ownership/*` certificate of source B
certifies a service that source A never covered, and B0 answers exact empty.

Test: `test_current_ledger_lets_one_instances_relation_wide_certificate_certify_another_instances_partition`.

### Proposed amendment

A coverage partition is `(tenant, provider, source_instance, native_scope, relation, partition_key)`:
- `<unscoped>` and `*` are scoped to one native scope;
- a certificate counts only for its own scope;
- a missing certificate is never empty;
- an incomplete certificate dominates;
- a multi-source query is certified only if every required partition is certified.

The reference semantics are `tide/coverage_registry.py`, which is not connected to the ledger.

### Alternatives

| Option | Wording | Pros and cons |
|---|---|---|
| A (proposed) | Full source qualification, as above | Removes L-1 and L-3. Needs a migration and reader change. |
| B | Qualify only `<unscoped>` and `*` by source instance; keep project and service keys tenant-wide | Smaller change. Does not cover identical native ids in two instances unless the keys are already instance-qualified tokens. |
| C | Keep tenant-wide partitions; forbid `*` registrations when more than one instance exists for a relation | No schema change. Blocks multi-repository GitHub (L-3 remains). |

### Distinguishing tests

`tests/test_coverage_registry.py`:
- **Positive:** `test_two_repositories_in_one_tenant_register_the_same_relation_wide_partitions`.
- **Negative:**
  - `test_a_relation_wide_certificate_speaks_only_for_its_own_scope`;
  - `test_one_fully_covered_source_does_not_complete_a_multi_source_query`;
  - the L-1 characterization, which must flip.

### Implementation consequences

- A ledger migration: `scope_partitions`, `coverage` and `coverage_dependencies` gain source qualification.
- The reader's certificate lookup filters by scope.
- `register_scope` accepts the same relation-wide key per scope.
- Connectors pass the native scope.
- Q-C2 `coverage_ref` carries the qualified partitions.
- Frozen AT01 coverage, which is single-source, must replay unchanged.

**Approvals:** Abhishikth (registry partition definitions, the `github-source-v1` mapping) and Arnold (A2).

## 2. D-5 · C-02 cross-instance identity isolation

### Existing wording

- **TC, C-02:** "Tenant, fact ID/version, qualified entities and immutable source/version plus required
  resources in model, store_codec — Integrated on fixtures. Native ownership identity agreement pending."
- **SCC, P-14/1:** "Never merge source instances by display name."

### Defect L-2 (current behaviour, not acceptable for production)

Instance B, reusing instance A's fact id with a new version, closes A's open version, and the ledger records a
move.

Test: `test_characterization_a_new_version_under_a_colliding_fact_id_moves_the_fact_across_instances`.

### Proposed amendment

Fact identity is source-instance-qualified. An upsert or reconciliation from instance B whose fact id holds an
open version owned by a scope of instance A is refused (`LedgerIntegrityError`). Moves between scopes of the
same instance stay allowed.

### Alternatives

| Option | Wording | Pros and cons |
|---|---|---|
| A (proposed) | Refuse cross-instance supersession in the ledger | Enforced centrally; one check in `_replace_fact` |
| B | Require fact ids to be prefixed with the source instance, validated at `ChangeEvent` | Also blocks exact collisions; constrains connector id format |
| C | Status quo plus a connector obligation | No ledger change; relies on every connector (today GitHub tokens are `github:<instance>:…`) |

### Distinguishing tests

- **Positive:** the L-2 characterization flips to a refusal.
- **Negative:** `test_scope_membership_is_enforced` and the existing within-instance move tests stay green.
- **Exact collisions:** `test_characterization_identical_event_and_fact_ids_across_instances_fail_closed`
  stays green.

### Implementation consequences

- An owner check against the current version's partition scope on upsert. Today this check exists for
  deletions only.
- Repository transfer between instances becomes withdraw-and-re-ingest, consistent with D-4.

**Approvals:** Arnold (A2) and Abhishikth (source identity).

## 3. D-6 · The nine K-1 identity decisions

### Existing wording

- **r2 §5.4, K-1:** "One C-14 key and codec shared by A1 and A3 … Decides A-2, A-3, A-4, A-10 and N-2 together,
  through K-1a to K-1h."
- **r2 §5.4 convergence:** C1–C7. In particular:
  - **C2:** "The field set is everything both designs already agree on … To it are added the outcomes of the
    three semantic questions."
  - **C4:** "Surrogate code points are refused at the boundary."
  - **C7:** "The shared key ships with fixed test vectors."

| Row | Question (r2 wording) | Owners | Arnold | Antony (proposed amendment text) | Abhishikth | Alternatives | Distinguishing test (from Antony's or Arnold's wording) |
|---|---|---|---|---|---|---|---|
| K-1 | One C-14 key and codec shared by A1 and A3 | All four | APPROVE | APPROVE | — | two keys (status quo): every A3 lookup misses A1 evidence | same hand-authored bytes through A1 emission and A3 lookup; equal digests with unequal bytes refused |
| K-1a | Where the shared key function lives, and who maintains it | All four | APPROVE | AMEND: `tide.canonical_key`; implementer Alen (**proposed reassignment: Arnold**), codec review Abhishikth | — | inside A3 `guarded.identity`; inside A1 | static exclusion of A3, A2, I/O and oracle imports |
| K-1b | Certificate scopes, resource universe, or both (N-2) | Antony, with Abhishikth | — | AMEND: both | — | scopes only; universe only | change each with the other fixed, including an exact empty answer |
| K-1c | Whether the mapping scope goes in the key | Abhishikth, Antony | — | AMEND: bind scope, revision, digest | — | revision and digest only | equal mapping bytes and revision under two projects give different keys |
| K-1d | ACL publisher and upstream lineage in the key | Antony, Arnold | AMEND: keep until a rotation is proven | AMEND: include | — | exclude if N-1 trigger 3 is adopted | publish with a different upstream under the same ledger lineage: different keys |
| K-1e | Encoding and surrogate handling (A-3) | Abhishikth | — | Abhishikth's decision | — | ASCII-escaped vs literal UTF-8; surrogate refusal is needed in both | surrogate pair vs escaped pair collision vector |
| K-1f | Instant and selector representation (A-4) | Abhishikth, Antony | — | APPROVE typed selectors and six-digit Z instants | — | integer µs or `"NOW"` (`a3-fixed-1`) | timezone-equivalent inputs; naive rejection; fixed vs dynamic modes at the same point |
| K-1g | Schema tag and version strings (A-10) | Abhishikth | — | Abhishikth's decision | — | `a1-key-v0` / `a3-fixed-1` / a new tag | vectors with a changed tag never equal |
| K-1h | Ratification of the complete key | All four | APPROVE conditional (full-string equality; both lineages; no epoch or generation fields; shared vectors) | AMEND: after all four review one revised list and vectors | — | — | one positive interoperation and one refusal per semantic field |

**Implementation consequences.** A1-M1 cannot start until all nine are decided. A3's `a3-fixed-1` must
migrate to the shared key. Existing A2 evidence keys are opaque, so no migration is needed there.

**Approvals:** per row, as above. Abhishikth's reply is outstanding on every row he owns.

## 4. D-1 · S-1 source dependency tracking

### Existing wording (r2 §12.3)

"A1 emits `dependencies.sources` as the sorted union of `(source_id, version, resource_id)`, additional
sources included (§9.3). A2 decides how it indexes and invalidates them (Q-S1 to Q-S4, §15.3)."

### Proposed amendments, both on record

| Option | Wording | Owner |
|---|---|---|
| (a) Fact-carried, implemented on phase-2-arnold | "A2 does not index sources separately. A `SourceReference` is part of the immutable fact version that carries it … Install verifies that every listed source is carried by a fact version in the record dependencies or witnesses." Connector obligation: re-emit citing facts when a source changes. | Arnold |
| (b) Indexed | "Index a tenant/source-qualified union of every source/version/resource tuple alongside fact dependencies. A2 invalidates both old and new images on a revision or ACL-resource change." | Antony |
| (c) Both | Keep (a)'s install verification and add (b)'s index | — |

### Distinguishing tests (Antony's)

- resource reassignment with unchanged fact identity;
- shared source withdrawal without re-emission (fires under (b), not under (a));
- previously absent join partner.

Arnold's existing test is `test_source_dependencies_are_verified_against_the_dependent_fact_versions`.

### Implementation consequences

Option (b) or (c) needs:
- a `source_dependencies` table and a migration;
- source-change events from connectors;
- a definition of "ACL-resource change": a policy event or a data event.

**Approvals:** Arnold and Antony.

## 5. D-2 · N-1 publisher lineage rotation

### Existing wording (r2 §12.3)

"A lineage stored with the policy epoch in one writer transaction, rotated on restore and on any
non-continuous publication. Migration 0007 and `CertifiedPin.lineage` provide one on topic branches; its scope,
who mints it, and its rotation triggers need confirming (Q-L1 to Q-L3)."

### Proposed amendments

| Option | Wording | Owner |
|---|---|---|
| Automatic (trigger 3) | Rotate in the same writer transaction "on an ACL publication whose publisher or upstream lineage differs from the stored one." | Arnold |
| Explicit | "Rotate on restore or broken continuity. Reject stale competing publications without rotation. Require explicit rotation and fresh certification on authority replacement." | Antony |

**Agreed interim rule** (Antony's C-17 review): rotate and recertify explicitly before replacing a publisher.

### Distinguishing tests

- **Positive:** publisher P1 → P2 with a continuous epoch. Automatic rotation dirties READY evidence. The
  explicit option refuses the publication until rotation.
- **Negative:** the same publisher, epoch n → n+1. No rotation.
- **Antony's:** policy-only rotation; restore at repeated epochs.

### Implementation consequences

- **Automatic:** a check in `publish_permission_snapshot` and in `certified_acl` (both owners' code).
- **Explicit:** a refusal path for differing publishers.

Both are safe while K-1d keeps the publisher in the key.

**Approvals:** Antony and Arnold.

## 6. D-3 · R-6 compiler version validation

### Existing wording

- **r2 §12.3, R-6:** "Add the key schema and compiler revision to the install fence (C-16)."
- **TC, C-16:** "Tenant, lineage, data and policy epochs, coverage and mapping generations."
- **Antony, J-3:** "…compiler fence and joint replay pass. Test an equal-index unequal-key attempt and a
  changed compiler at install."

### Proposed amendments

| Option | Wording | Owner |
|---|---|---|
| Reuse check | The fence is unchanged. The compiler revision goes in the metadata (R-1); `reusable` refuses an entry whose revision differs from the deployed compiler. The key schema is already in the key (K-1g). | Arnold |
| Install fence | The compiler revision joins the install fence | r2 recommendation; Antony's J-3 wording |
| Both | Fence at install and a check at reuse | — |

### Distinguishing tests

- **Positive:** `a1/0.1.0` installs, then `a1/0.2.0` is deployed with no ledger write in between. Only the
  reuse check refuses the old READY entry.
- **Antony's:** a changed compiler at install.
- **Negative:** the same revision is reused.

### Implementation consequences

- The reuse check needs the R-1 metadata column.
- The fence option needs the compiler revision passed to `install`. Today's `Fence` holds ledger heads only.

**Approvals:** Arnold and Antony. R-6 names Arnold alone in r2, but J-3 is all four.

## 7. D-9 · Other unresolved production A1 blockers

From r2 §12.4 and §13, with positions as recorded:

| Row | Blocks | Positions | What is needed |
|---|---|---|---|
| A-1 boundary | A1-M1 | Arnold and Antony APPROVE | Abhishikth and Alen |
| A-2, A-3, A-4, A-10 | A1-M1 | Antony AMEND (A-2) | Abhishikth (decided under K-1) |
| N-2 resource universe | A1-M1 | Antony AMEND | Antony's own row; follows K-1b |
| A-5 payload, A-6 ordering, A-7 role names | A1-M3 | Antony AMEND (A-5) | Abhishikth |
| A-8 refusals | A1-M2 | Antony APPROVE | Abhishikth |
| A-9, N-3, N-4 | A1-M3 | Antony APPROVE, APPROVE, AMEND; Arnold APPROVE (A-9) | remaining owners |
| R-1 metadata, R-3 witness slots, R-4 compile epoch | installation; A1-M3 | Arnold: APPROVE, APPROVE, AMEND (R-4 implemented) | Abhishikth (R-1) |
| R-5 coverage (Q-C2…Q-C5) | A1-M4, installation | Arnold AMEND | Abhishikth; D-4 |
| R-8 VT certification; trusted next-change bound | A1-M6 (NOW/LATEST) | Arnold AMEND (implemented) | Antony's temporal proposal |
| A-11 memory | A1-M5 | Arnold APPROVE | Abhishikth |
| N-5 public refusals | installation | Antony APPROVE | — (Antony's row) |
| J-1, J-2, J-3 | A1-M7, guards, installation | Arnold and Antony APPROVE | Abhishikth and Alen |
| P-14, P-17 | guard narrowing; public failure order | open | all four |
| Integration prerequisite | A1-M1 integration tests | migrations 0006, 0007 and 0008 not on `phase-2-integration` | team approval to integrate (Q-L3) |
| Ownership | A1 authoring and implementation | **reassignment accepted in principle; pending confirmation** by Alen, Abhishikth and Antony | explicit confirmation |
| Authorization | production A1 | not given | explicit authorization |

Production A1, guarded A3, A4 and public delivery stay **disabled** until these are closed.
