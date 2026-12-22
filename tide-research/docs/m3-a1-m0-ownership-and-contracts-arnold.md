# M3: A1-M0 ownership reassignment and shared-contract reconciliation (proposal for approval)

**Author:** Arnold. **Date:** 2026-12-22. **For:** Alen, Abhishikth and Antony.
**Reassignment status (2026-12-22):** accepted in principle by the project lead, and recorded as a
**proposed reassignment pending explicit confirmation** from Alen, Abhishikth and Antony.
- Alen keeps his decision authority. Nothing is approved on his behalf.
- Every future oracle modification requires independent correctness review by Abhishikth.
- Authorization-sensitive changes also require Antony's review.

**Status:** proposal. Nothing in this document approves a decision, and nothing here records a position for
Alen.

**Sources**
- A1-M0 r2 package: `feature/alen-production-a1` at 32b7b68; files 07 and 09; manifest verified.
- Arnold's positions: `docs/a1-m0-r2-decisions-arnold.md` at 551eeb3.
- Antony's positions: `docs/enterprise-acl/a1-decisions.md` (c5cebe7, on `antony-phase-2` at c9b6117), and
  `c17-integration.md`.
- Contract definitions:
  - `docs/team-contracts-v1.md` (C-01 to C-17, P-14 record, C-08 and failure decisions);
  - `docs/shared-contract-closure.md` (P-14/1, P-17/1, registry v1, C-08 v2, C-09, C-17).
- Abhishikth: no A1-M0 row position is on record on any published branch. His canonical-source-identity
  document places A1-M0 outside its scope.

**Status labels**

| Label | Meaning |
|---|---|
| **APPROVED** | Every named owner has approved |
| **POSITIONS** | Some owners recorded approve or amend; others are outstanding |
| **UNRESOLVED** | No owner recorded anything |
| **IMPL** | Behaviour exists in code, which is not approval |

## 1. Ownership reassignment

### 1.1 What Alen held

Four kinds of responsibility:
1. **Approving owner** on the "All four" rows: A-1, A-9, J-1, J-2, J-3, K-1, K-1a and K-1h, plus P-14, which
   is not an A1 row.
2. **Author and maintainer of the proposal.** Every recommendation in the 30 rows is his. Each revision (r3)
   needs an author.
3. **Producer.** C-09 (A1 → A2 guards) and TIDE §8.1 (production A1). In Antony's K-1a amendment, he is the
   implementer of `tide.canonical_key`.
4. **Independent oracle and expectations.**
   - C-08 harness ↔ Alen.
   - The registry v1 condition: "Alen independent expectations".
   - The packet-revision rule: "separate Alen parser".
   - Co-review of P-17 with Antony.

**Alen remains reachable.** He is preparing the GPU environment. The default below is therefore that he
**keeps his approving-owner seats**. Arnold takes over the *work* (authoring, implementation and oracle
maintenance), not the *votes*. A seat moves only if Alen or the team says so explicitly.

### 1.2 Reassignment matrix

| Item | Original owner | Original proposal | Recorded positions | Expertise | Proposed owner | Independent reviewer | Dependencies | Acceptance evidence | Remaining disagreement |
|---|---|---|---|---|---|---|---|---|---|
| A-1 boundary | All four (Alen seat) | A1 neither reads, transacts nor installs (§2) | Arnold APPROVE; Antony APPROVE; Abhishikth, Alen — | architecture | **Alen keeps seat**; Arnold drafts r3 text | Abhishikth, Antony | none | static import check; no ledger, network or clock access in `compile` | none recorded |
| K-1 shared key | All four | C1–C7 convergence | Arnold APPROVE; Antony APPROVE | codec, A3 lookup | Alen seat; r3 by Arnold | Abhishikth (codec) | K-1a…h | shared byte vectors run by A1 and A3 suites (C7) | none on K-1 itself |
| K-1a key module home | All four | one shared module (C1) | Arnold APPROVE; Antony AMEND: `tide.canonical_key`, **implemented by Alen**, codec reviewed by Abhishikth, lookup and install verified by Antony and Arnold | codec, packaging | **Implementer: Arnold** (proposed), replacing Alen; seat stays with Alen | codec: Abhishikth; lookup: Antony | K-1 field set | static exclusion of A3, A2, I/O and oracle imports; vectors | implementer change needs Antony's and Alen's acknowledgement |
| K-1h ratification | All four | ratify complete key | Arnold APPROVE conditional (four conditions); Antony AMEND: ratify after all four review one revised list and vectors | all | Alen seat | all four | revised field list | one positive interoperation and one refusal per semantic field | compatible: Antony's procedure satisfies Arnold's conditions |
| A-9 structural check | All four | membership atoms are effective in P; not P-14 | Arnold APPROVE; Antony APPROVE | semantics | Alen seat | Abhishikth | none | replay both cross-project counterclaims under A and B | none recorded |
| J-1 joint replay | All four | closure sequence with Antony's gates | Arnold APPROVE with additions; Antony APPROVE | replay, oracle | Alen seat; **replay harness: Arnold** | Abhishikth (correctness), Antony (security) | production A1, J-3 | §14 sequences on four templates; independent comparison at the sealed point | none recorded |
| J-2 guards | All four | keep all four C-09 guards until P-14 | Arnold APPROVE; Antony APPROVE | semantics | Alen seat | — | P-14 | seed 2 step 65 and seed 8 step 16 replays | none |
| J-3 installation | All four | only after §11 | Arnold APPROVE with additions; Antony APPROVE | A2 | Alen seat | Antony | §11 rows | equal-index unequal-key attempt; changed compiler at install | none |
| P-14 | All four | A vs B unresolved | Abhishikth proposes A (shared-contract closure); Antony supports A conditionally and amends any narrowing; Arnold requested explicit cardinality; Alen preserved both | semantics | Alen seat | — | — | both versioned regressions kept | **open** |
| Proposal authorship (all 30 rows, r3) | Alen | r2 text | — | all | **Arnold**, as editor; every changed recommendation is marked "Arnold, r3", never attributed to Alen | Abhishikth, Antony review every r3 change | owner replies | changelog r2 → r3; manifest | — |
| Production A1 implementation (§8.1) | Alen | gated | — | compiler | **Arnold**, after explicit authorization | correctness: Abhishikth; security: Antony | A1-M1 gate (§13) | A1-M1 criteria (file 06, revised per Antony's AC changes) | authorization not given |
| C-09 guard emission | Alen (A1 → A2) | four provisional guards | Arnold and Antony both keep all four | semantics | Arnold, with the compiler | Abhishikth | P-14 | AT01 strict lanes; guard completeness experiment | none |
| Independent oracle and expectations | Alen | D4.3 at 74378ff | — | independent evaluation | **Arnold maintains**; oracle changes gated (§1.3) | **Abhishikth must approve every oracle change**; Antony for policy parts | — | 3,241 oracle tests; independence checks | — |
| P-17 co-review | Antony and Alen | partial ordering | — | failure semantics | Alen seat; Arnold drafts | Antony | — | — | open |

### 1.3 Controls when Arnold owns both compiler and oracle

1. **Separate change streams.** No commit touches both `tide-oracle/` and production compiler code. Every
   oracle change carries its own justification and an Abhishikth correctness sign-off. Policy-related changes
   also need Antony.
2. **Independence enforcement.** The existing oracle independence tests stay mandatory. Production A1 may
   not import the oracle; the oracle may not import `tide/`, `tide.canonical_key` or A1. This is checked
   statically in both suites.
3. **Expectations written before behaviour.** New distinguishing cases are added as separately versioned
   fixtures. Their expected results are written and reviewed (Abhishikth) before the production behaviour
   exists. Frozen AT01 fixtures and historical results are never regenerated.
4. **Differential gate.** A production change is accepted only when the oracle agrees independently, or the
   disagreement is recorded as a named semantic split (as with P-14). Correlated defects are guarded by the
   reviewer writing at least one adversarial case per milestone.
5. **No self-approval.** On rows where Arnold is also an approving owner, his position counts once. A
   reviewer from another owner is always required.

**Request.** Alen, Abhishikth and Antony: approve or amend §1.2 and §1.3.

## 2. Shared-contract reconciliation matrix

The status column uses the labels above. "Arnold" and "Antony" are their recorded positions.

| ID | Definition (authoritative source) | Arnold | Antony | Abhishikth | Implementation | Status | Remaining disagreement |
|---|---|---|---|---|---|---|---|
| C-06 | Principal, roles, rules, PinnedRead epoch and generation (team-contracts) | — | Reconstruct the principal from admission authority and policy from the certified journal head; no supplied epoch | — | IMPL on Antony's branch (`certified_acl`) | POSITIONS | live ACL freshness and shared lineage pending |
| C-08 v2 | Policy replay corpus and transport (closure doc) | — | Unique bindings, complete fresh coverage before deny precedence; unknown source withholds | — | IMPL oracle D4.2 and research v2 corpus | UNRESOLVED as a contract | partial outage, overlapping scopes, inherited ACLs |
| C-09 | LogicalGuard(relation, key_kind, key_value) (team-contracts) | keep all four guards; canonical wildcard `(relation, *, *)` (R-9) | keep all four; needs insertion, missing-partner, unscoped and moved-partition dependencies | — | IMPL in A2 matcher | POSITIONS | narrowing waits for P-14 (J-2) |
| C-10 | Union of FactReference plus non-record dependencies | (via S-1) | needs dependencies even for empty results | — | IMPL `EvidenceDraft.record_dependencies` | POSITIONS | completeness unverified without production A1 |
| C-13 | Rows, witness slots, dependencies, guards, compile epoch | R-3 open; R-4 AMEND (data epoch, implemented) | preserve full native proof separately from public bytes | — | storage IMPL | POSITIONS | R-3 witness slot meaning |
| C-14 | Canonical key (K-1) | K-1 APPROVE; K-1h conditional | K-1 APPROVE; K-1a/b/c/d/h AMEND; K-1f APPROVE | **K-1b/c/e/f/g and A-2/3/4/10 not on record** | `a3-fixed-1` (Antony) and `a1-key-v0` (proposal); none shared | POSITIONS | K-1b (both restrictions), K-1c (mapping scope) await Abhishikth |
| C-16 | Install fence | R-6 AMEND: fence unchanged; compiler revision as a reuse check | J-3: compiler fence at install | — | IMPL fence equality, R-2, R-4 | POSITIONS | **R-6: compiler revision in the fence (Antony) vs a reuse check (Arnold)** |
| C-17 | Pinned generation plus fence at buffered decision | release rows reviewed (d04d7e8) | rows 5–6 approved, 1–4, 7, 8 amended; recover and claim contract | durable fresh integration uses private helpers | IMPL release journal and claims | POSITIONS | multi-host writer; application ↔ ledger bridge |
| P-14 | Membership interpretation A vs B | explicit cardinality requested | supports A conditionally; amend any narrowing | proposes A | B0 = A; D4.3 = B (both regressions kept) | UNRESOLVED | A vs B |
| P-17 | Failure ordering (closure doc) | — | A-8 APPROVE (internal typed refusals) | — | B0 order and oracle order differ on combined inputs | UNRESOLVED | public ordering, conflict encoding |
| Q-C1 | Partition identity (r2 §15.1) | source-qualified partition keys; needs registry definitions | defers to A2 and registry owners | not on record | **not implemented**; reference component `tide/coverage_registry.py` (proposal v0) | UNRESOLVED | partition key format |
| R-4 | `compile_epoch` | AMEND: `fence.data_epoch`, plus install refusal | — | — | IMPL (R-4 rule, tested) | POSITIONS (Arnold only) | — |
| R-5 | Coverage certificates; Q-C1–Q-C5 | AMEND (Q-C2: `certification()` list as metadata; Q-C3: A2 supplies, verifies at install) | defers | not on record | partial IMPL: install now refuses uncertified declared coverage (this branch) | POSITIONS | Q-C1, Q-C3 owner |
| R-6 | Fence scope | AMEND (above) | wants the compiler fence (J-3 wording) | — | — | POSITIONS | **yes** (see C-16) |
| S-1 | Source dependency representation | AMEND, IMPL: no separate index; sources verified against fact versions; connector re-emits citing facts | **AMEND: index a tenant/source-qualified union alongside facts; invalidate on revision or ACL-resource change** | — | Arnold's model IMPL on phase-2-arnold | POSITIONS | **yes**: index vs fact-carried |
| K-1d | Publisher and upstream lineage in the key | AMEND: keep until a rotation is proven, removable by decision | AMEND: include alongside authority lineage | — | `a3-fixed-1` includes them | POSITIONS, converging | none on inclusion |
| N-1 | Authority lineage | AMEND: auto-rotate on publisher change (trigger 3) | AMEND: singleton 0007; **explicit rotation and recertification on authority replacement**; reject stale competing publications | — | IMPL 0007 singleton; trigger 3 not implemented | POSITIONS | **trigger 3: automatic vs explicit** |

### 2.1 Abhishikth's identity decisions

These are the nine source-instance identity decisions: K-1 and its sub-decisions K-1a–K-1h. Abhishikth is a
named owner on K-1, K-1a, K-1b, K-1c, K-1e, K-1f, K-1g and K-1h. K-1d is Antony's and Arnold's.

| ID | Antony | Arnold | Abhishikth |
|---|---|---|---|
| K-1 | APPROVE | APPROVE | not on record |
| K-1a | AMEND | APPROVE | not on record |
| K-1b | AMEND (both restrictions) | — | not on record |
| K-1c | AMEND (bind mapping scope) | — | not on record |
| K-1d | AMEND | AMEND | — |
| K-1e | Abhishikth's decision | — | not on record |
| K-1f | APPROVE (typed selectors, six-digit Z) | — | not on record |
| K-1g | Abhishikth's decision | — | not on record |
| K-1h | AMEND | APPROVE conditional | not on record |

**Every Abhishikth identity decision is outstanding.**

## 3. Outstanding owner decision requests

Each request gives the proposed wording, a positive case, a negative case, the security consequence, the
regression and who must approve.

### D-1 · S-1 source index (Arnold, Antony)

**Wording options.**
- (a) *Fact-carried*: sources are immutable parts of the fact version and verified at install. A source change
  is a new fact version. Connectors re-emit citing facts.
- (b) *Indexed*: A2 keeps a tenant- and source-qualified index of (source_id, version, resource_id) and
  invalidates on any revision or ACL-resource change.

**Cases.**
- *Positive, distinguishing (b):* a shared source S is withdrawn while the citing facts are not re-emitted.
  Under (a), nothing fires until the connector re-emits. Under (b), evidence goes DIRTY.
- *Negative:* an unrelated source changes. Neither option fires.

**Security consequence.** Under (a) a missed re-emission leaves stale evidence reusable. The policy epoch still
guards ACL changes.

**Regression.** Antony's three cases: resource reassignment with unchanged fact identity, shared source
withdrawal, previously absent join partner.

**Approvals:** Arnold and Antony.

**Arnold's note.** Option (b) can be added without breaking (a). I am willing to amend toward (b) if Antony
confirms that ACL-resource changes go through the index and not only through the policy epoch.

### D-2 · N-1 trigger 3 (Arnold, Antony)

**Wording options.**
- *Automatic:* a publication whose publisher or upstream lineage differs rotates the lineage in the same
  writer transaction.
- *Explicit:* replacing the authority requires an operator rotation and recertification, and a differing
  publication is rejected until then.

**Cases.**
- *Positive:* publisher P1 → P2 with a continuous epoch. Automatic rotation dirties the evidence. Under the
  explicit option the publication is refused until rotation happens.
- *Negative:* the same publisher, epoch n → n+1. No rotation under either option.

**Security consequence.** Both are safe while K-1d keeps the publisher in the key.

**Regression.** Policy-only rotation; restore at repeated epochs.

**Approvals:** Arnold and Antony. Interim rule, already agreed in Antony's C-17 review: rotate and recertify
explicitly.

### D-3 · R-6 compiler revision (Arnold, Antony)

**Wording options.**
- *Fence:* the compiler revision joins the install fence.
- *Reuse check:* the compiler revision is stored in metadata (R-1), and `reusable` refuses a different
  deployed revision.

**Cases.**
- *Positive:* `a1/0.1.0` installs, then `a1/0.2.0` is deployed with no ledger write in between. With the
  fence, only *new* installs differ, and the old READY entry is still served unless reuse also checks. The
  reuse check refuses it.
- *Negative:* the same revision. Reused under both.

**Regression.** Antony's "changed compiler at install" plus the reuse case above.

**Approvals:** Arnold and Antony. Both may be required together.

### D-4 · Q-C1 partition identity (Abhishikth, Arnold)

**Proposed wording.** A coverage partition is (tenant, provider, source_instance, native_scope, relation,
partition_key).
- `<unscoped>` and `*` are scoped to one native scope.
- A certificate counts only for its own scope.
- Implemented as tested reference semantics in `tide/coverage_registry.py`. It is not wired into the ledger.

**Cases.**
- *Positive:* two repositories, each with `commit_with_author/*`. Today the second registration fails. Under
  the proposal each certifies independently.
- *Negative, a priority finding:* source B's complete `ownership/*` makes a service that source A never
  certified read as complete, and B0 answers exact empty today. Under the proposal this is MISSING.

**Security consequence.** False certified absence across sources.

**Regression.**
- `test_coverage_registry.py`: 21 proposal cases and 2 ledger characterizations.
- After decision: a migration, a reader change, and `coverage_dependencies` qualified by source instance.

**Approvals:** Abhishikth (registry partition definitions) and Arnold.

### D-5 · C-02 fact identity across source instances (Arnold, Abhishikth)

**Proposed wording.** Fact identity is source-instance-qualified. An upsert from instance B that supersedes an
open version held by instance A is refused.

**Cases.**
- *Positive:* jira:other reuses fact id `issue-1` with a new version. Today it closes jira:demo's version and
  moves the fact. Under the proposal it is refused.
- *Negative:* a move between two scopes of the *same* instance is still allowed.

**Security consequence.** Cross-connector history takeover inside a tenant. This is mitigated today only by
connector-side namespacing.

**Regression.** `test_characterization_a_new_version_under_a_colliding_fact_id_moves_the_fact_across_instances`
flips to a refusal.

**Approvals:** Arnold (A2) and Abhishikth (source identity).

### D-6 · K-1 identity rows (Abhishikth)

K-1b, K-1c, K-1e, K-1f, K-1g, A-2, A-3, A-4 and A-10 need Abhishikth's reply. Antony's amendments are the
current reference text.

### D-7 · Reassignment (Alen, Abhishikth, Antony)

Approve or amend §1.2 and §1.3. In particular:
- Arnold as the K-1a implementer, in place of Alen;
- Arnold as the r3 editor;
- Arnold as oracle maintainer, under Abhishikth's change approval.

### D-8 · P-14 and P-17 (all four)

These are unchanged and open. No implementation on this branch depends on either.
