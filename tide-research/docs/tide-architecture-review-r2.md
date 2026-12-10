# TIDE architecture review · r2

**Proposed review. Team approval pending.** Source reviewed from `origin/alen-phase-2` at `01c79be002482911584753aad4b7839f8724b19b`, `docs/phase 2/TIDE_Architecture_Decisions_DRAFT.md`, r2 dated 10 December 2026. The corresponding read is `git show '01c79be:docs/phase 2/TIDE_Architecture_Decisions_DRAFT.md'`. The branch adds the draft and the two Phase 2 specifications. Both specification Git blobs match the copies on `main`. `[T]` refers to TIDE Technical Research Specification v1.0 and `[M]` to AEKOS Phase 2 Master Technical Specification v2.0. `[M §1.1]` gives `[T]` precedence for exact-query correctness. Each disposition below is a reviewer recommendation for the stated scope, rather than a recorded team approval. [TIDE v1.0](../../docs/phase%202/TIDE_Technical_Research_Specification_v1.0.docx) · [Phase 2 master](../../docs/phase%202/AEKOS_Phase2_Master_Technical_Specification_v2.0.docx)

## Executive summary

Approve the standalone package boundary, independent oracle, and separation between logical guard generation and transactional persistence. Adopt the existing M1.4 registry as the initial research contract for all four templates. Require an explicit read fence, coverage certificate and dispatch-time authorization before the product uses exact results or reusable evidence. Decide the evidence envelope, invalidation semantics and transaction boundary together before the guarded execution work starts.

The brief’s 86-test, ownership-only progress report is earlier than the workspace implementation. The current standalone package binds and evaluates `service_owners`, `open_high_priority`, `count_open_high_priority` and `issue_resolvers` v1 over synthetic certified views. All 33 issue cases run as 52 evaluator comparisons, and the research suite passed **106 tests** during this review. Backend regressions are recorded separately below. `main` is at `8bf84f9`. The standalone work exists in the working tree. Production source mappings, a certified ledger adapter, pinned production authorization and an independent oracle run remain open. [M1.4 architecture](m1-exact-evaluator.md) · [Acceptance checklist](m1-acceptance.md)

The proposed [shared contracts](tide-shared-contracts-proposed-v1.md) separate C-01 through C-08 for the fresh M1 gate from the later guarded execution contracts C-09 through C-17. Alen, Arnold and Antony can build and test their M1 pieces against neutral fixtures and narrow ports. Production approval, a release baseline tag and any change to existing query semantics remain team decisions.

Recommended dispositions for the 24 OPEN items are four already satisfied in research (O-1, O-4, O-5, O-24), one accept (O-18), 17 accept with amendments, and two requiring further investigation (O-9 and O-23).

## Review of the five r2 ADRs

| Original ADR | Review disposition and amendment |
| --- | --- |
| **TIDE-ADR-01 · B0 versus the independent oracle** | **Accept.** The TIDE baseline table uses “oracle” for B0, while TIDE’s benchmark rules and the master explicitly require an independent implementation. Keep B0 as the fresh reference and performance baseline, and document Alen’s independent oracle as the acceptance comparator. Antony reviews fixture ACL semantics, and the comparator checks abstention and complete witnesses. |
| **TIDE-ADR-02 · Package placement** | **Accept with amendments.** Retain root `tide-research/`, Python 3.11+, and the independent dependency/test boundary. Root placement already works. Add an import-boundary check and release manifest. Record both Phase 1 commit IDs and the identical executable trees. Clarify the release tag choice through O-19. |
| **TIDE-ADR-03 · Shared evidence types** | **Accept with amendments.** Abhishikth owns the shared semantic schema and version. Alen proposes fields and owns construction behavior. Allow one stable shared import surface to re-export the existing separated modules. Arnold owns the persistence schema and Antony owns public projection. |
| **TIDE-ADR-04 · Logical guards versus installation** | **Accept with amendments.** Alen generates conservative guards and dependency records. Arnold owns indexes, matching and atomic mutation/installation. Supply an explicit read/write context and validation fence to installation. A1 does not independently begin or commit inside A3. Validate visibility again at dispatch. |
| **TIDE-ADR-05 · Relation schemas and enums** | **Accept with amendments.** Publish the existing four-template v1 research registry as the proposed shared entry point. PD-5’s issue-first sequence remains a useful build order. Ownership and Resolvers cases are already available. Keep independent fixture configuration and pin the same canonical semantics on both sides of an equivalence run. Production source profiles still need sign-off. |

## Complete review of the 24 OPEN items

### O-1 · Relation names, fields and join keys for ownership, resolution links, commits, authors

R2 leaves the schemas open and asks Abhishikth to publish registry v1 before guard generation. TIDE defines typed positive conjunctive queries, the template meanings and the three-join bound. The master distinguishes authorship, issue resolution and ownership. [T §4, §6.1–6.2, M §4.1, §5.1, §17.1]

**Already satisfied by existing implementation — research scope.** The current registry uses unary ownership, an issue membership relation shared by List and Count, and `Issue → Resolves → CommitWithAuthor → Author`. Tenant and native source-instance keys prevent cross-installation matches. The issue anchor provides an independent ACL within three joins. A separate `AuthoredBy` atom with no issue anchor shifts authorization onto the edge. Adding both can exceed the stated join limit. Retain the four-atom design and sign a relation/discriminator registry before generating guards or adapting SQL.

Abhishikth publishes the schema and tests round trips and exact rows. Arnold checks storage, indexing and completeness. Antony checks every atom’s policy scope. Alen checks independent join and guard cases. All four approve incompatible changes and source owners validate native identity inputs. [C-01, C-02, C-07](tide-shared-contracts-proposed-v1.md#c-01--query-registry-and-validation)

### O-2 · Enum sets for “open” status and “high” priority

R2 leaves enum members open. PD-5 lets Alen start the issue oracle with parameters supplied by fixtures. TIDE requires declared sets and defines Count using the same visible set as List. [T §6.2, M §4.1]

**Accept with amendments.** Research v1 already fixes `OPEN` and `HIGH`/`CRITICAL`. Native Jira workflow and priority values map through versioned source profiles. GitHub state and any approved priority field follow a distinct mapping. Display labels or a global ordinal could silently change counts across projects. Keep explicit fixture configuration, and pair the same definition and digest with each B0/oracle agreement run. Missing or undecidable visible matches withhold exactness. The mapping pin prevents silent replay divergence and should fence later reuse.

Abhishikth owns semantics. Arnold supplies source manifests and mapping replay. Source owners approve native tokens and workflow/priority schemes. Alen verifies unknown-value, renamed-label and versioned List/Count cases. Antony reviews outward status when coverage contains protected records. [C-03](tide-shared-contracts-proposed-v1.md#c-03--workflow-mapping-pin)

### O-3 · `resource_id` assignment per relation (ACL granularity)

R2 leaves resource assignment open and tasks Abhishikth and Antony with specifying it. TIDE requires tenant equality, default deny, explicit deny precedence, and ACL on every sensitive fact, edge and provenance source before evaluation. The master separates ACL semantics from atomic persistence. [T §6.1–6.2, §11, M §17.1]

**Accept with amendments.** Current facts carry their own resource, an independently checked provenance resource, and optional supporting resources/sources. Preserve a tenant-qualified ACL binding per assertion and source version. The commit-with-author assertion may require both the commit and separate authorship grants. A connector-wide grant or single issue ACL is too coarse for mixed-source witnesses. Coarse filtering can improve performance only if it preserves all permitted alternatives and still enforces precise read checks. Never use ingestion service-account scope as end-user authorization.

Antony owns the relation-to-resource policy. Abhishikth specifies type fields and visibility behavior, Arnold persists references and role/policy epochs, and Alen tests alternate witnesses and source denial. Antony and Abhishikth sign the policy contract, Arnold signs the storage mapping, and all four approve incompatible shared-field changes. [C-02, C-06](tide-shared-contracts-proposed-v1.md#c-06--authorization-view-and-revocation)

### O-4 · Template version identifiers

R2 asks for registry-defined version identifiers without choosing them. TIDE includes template version in canonical bundle identity and requires typed validation. The master assigns exact semantics and shared versioning to Abhishikth. [T §6.2–6.3, M §17.1]

**Already satisfied by existing implementation — research scope.** `bind_query` handles a closed `(template identifier, template_version=1)` registry for all four names. Include both fields in canonical keys so separate v1 templates cannot collide. Keep template version distinct from source mapping digest and the shared wire/schema revision. An unversioned registry or a global version counter would make compatibility and replay harder to establish. Reuse across a semantic change requires an explicit migration or rebuild.

Abhishikth publishes registry identity and upgrade rules. Arnold tests persistent keys, Alen tests fixture negotiation, and Antony checks route-level binding and sanitized errors. All four approve incompatible version/semantic changes. Test two distinct templates with v1, obsolete bindings and changed mappings. [C-01, C-14](tide-shared-contracts-proposed-v1.md#c-14--canonical-materialization-key)

### O-5 · Output shape of `issue_resolvers` (commits, authors or pairs)

R2 asks the registry to choose the output. TIDE requires a visible join of explicit links to commits and authors with authorized provenance. It leaves the projection unspecified. [T §6.2, §7 I2]

**Already satisfied by existing implementation — research scope.** Keep distinct `(commit_id, author_id)` rows with all four-atom witness vectors. Author-only output loses commit attribution, and commit-only output loses the requested resolver identity. An output row per derivation would confound set semantics and inflate counts or citations. Each pair requires an authorized issue, link, authored commit and author identity with source versions. The pair records source-attributed closure and authorship. Independent evidence is required for fix effectiveness.

Abhishikth publishes the projection. Arnold supplies canonical identities and occurrence history. Antony reviews safe public evidence. Alen compares complete alternative witnesses and overlapping closure episodes. All four review the contract before incompatible output changes, and source owners approve actual resolver-event profiles. [C-07](tide-shared-contracts-proposed-v1.md#c-07--fresh-evaluation-witnesses-and-outcomes)

### O-6 · `service_owners` “return a set” vs CONFLICT outcome

R2 asks how TIDE’s ownership set relates to the general `CONFLICT` response. Section 6.2 explicitly retains distinct visible owner alternatives. §11.1 lists general outcomes and allows conflict details only when visibly supported. [T §6.2, §11.1]

**Accept with amendments.** The current exact evaluator correctly returns both authorized claims from independent assertions. Preserve exact set semantics and permit the product to annotate disagreement using already authorized witnesses. A hard `conflict` would replace a defined exact answer, and winner selection would discard evidence. Distinguish competing ownership assertions from corrupt overlapping versions of one logical fact (`unavailable` after visibility filtering). Hidden alternatives must not trigger a badge or change the response status.

Abhishikth owns the exact result and Antony its public rendering. Alen verifies same-support, competing-owner and hidden-alternative cases. Abhishikth and Antony approve display behavior, with all four required to change the exact contract. [C-07, C-17](tide-shared-contracts-proposed-v1.md#c-17--resolution-and-authorized-dispatch)

### O-7 · Evidence bundle field differences (last validated epoch, completeness, single vs separate epochs)

R2 records that TIDE’s semantic envelope includes validation and completeness fields that its storage sketch omits, and the master’s compact record names a single epoch. R2 asks Alen to propose fields with four-way approval. [T §6.3, §11, M §5.1, §17.1]

**Accept with amendments.** Keep a semantic envelope with separate compile data epoch, last validated data epoch, policy epoch, scope certification reference, resolved temporal metadata and expiry, plus the exact payload and complete witnesses. A single epoch cannot represent independent policy and transaction time. Persist or prove reconstructability of every eligibility field. Initialize validation to the compile epoch. Advance it only when compatible revalidation establishes unchanged evidence. Current M1 results include read and authorization context but supply no bundle or atomic registration.

Alen drafts assembly and the field proposal. Abhishikth owns the shared schema, Arnold checks lossless storage and migrations, and Antony reviews policy and sanitized public projection. All four approve the schema. Verify restart round trips, stale policy and incomplete scope cases. [C-13](tide-shared-contracts-proposed-v1.md#c-13--evidence-bundle-and-state)

### O-8 · Evidence bundle `state` values

R2 states that the sources require cleanliness/freshness and atomic rows without defining a state enum. Alen is asked to propose the values for team approval. [T §6.3, §7 I5–I6, §8.2–8.3, §11, M §4.2]

**Accept with amendments.** Propose durable `READY` and `DIRTY` for the first guarded research run. Dirty means ineligible until an atomic rebuild/replacement. Expired, policy-incompatible and incomplete describe evaluated eligibility, with eviction represented by removal. An expanded lifecycle enum can help an async repair worker later, but duplicates independent time/policy conditions and complicates the proof initially. `READY` alone must not authorize reuse. M1 has fresh statuses and no bundle state to migrate.

Alen proposes behavior, Arnold implements atomic state transitions later, Antony verifies every read condition, and Abhishikth owns the type. All four approve the state semantics. Test concurrent marking, reads, replacement, expiration and partial failures. [C-13, C-16](tide-shared-contracts-proposed-v1.md#c-16--atomic-install-and-transaction-ownership)

### O-9 · Witness/cache budget value (`within_budget`)

R2 names the budget hook but leaves its numeric value open with Alen and Abhishikth. TIDE requires complete witnesses or cache bypass and bounds retained bytes and entries. [T §6.3, §8.1, §9, §11]

**Requires further investigation.** M1 retains complete witness sets. Before setting a limit, measure encoded bytes, dependencies/indexes, allocator overhead separately where measurable, and witness distributions per template. Four-way resolver derivations can dominate size even with one output pair. A row cap or silent witness truncation breaks completeness. Propose configured hard byte and entry ceilings with per-tenant isolation where appropriate, and bypass oversize installs without changing the fresh answer. Never expose a budget result that diagnoses hidden data.

Alen measures representative replay distributions and implements full accounting later. Abhishikth proposes experiment limits with Arnold’s storage and Antony’s tenant/isolation review. The experiment owners must approve the numeric configuration. Test fit, oversize, contention and identical answer/witness output across installs and bypass. [C-15](tide-shared-contracts-proposed-v1.md#c-15--admission-budget-and-research-controls)

### O-10 · Interim admission control before A4 (always-cache, LRU or other)

R2 identifies always-cache and LRU as TIDE controls, leaving the interim mode to Abhishikth. TIDE’s admission hypothesis requires rigorous baselines and a resource-matched comparison. [T §8.4, §13.1, M §4.1]

**Accept with amendments.** The fresh integration stays B0, with explicit no-cache semantics. When guarded experiments are authorized, compare bounded admit-on-eligible and LRU at the same measured limits and under explicit eviction rules. Unbounded always-cache is unusable for a fair fixed-budget comparator. Always-cache under limits needs a declared full-cache behavior. Admission changes work and memory, never authorization or answer semantics. Defer scoring and training until cost telemetry and controlled traces exist.

Abhishikth proposes the controls and later A4 study, Alen implements benchmark drivers, Arnold enforces comparable limits, and Antony checks quota side effects and isolation. Abhishikth and Alen approve experiment semantics with Arnold and Antony reviewing their boundaries. [C-15](tide-shared-contracts-proposed-v1.md#c-15--admission-budget-and-research-controls)

### O-11 · Guard `key_kind` values per template

R2 proposes `{tenant, relation, key_kind, key_value | WILDCARD}` from templates and bound parameters, with the concrete key kinds pending O-1. TIDE requires a guard per atom including empty results and permits conservative wildcards for unknown join frontiers. [T §6.3, §7 I4, §11]

**Accept with amendments.** Start with ownership `service_id`, membership `project_id`, resolver `issue_id` on `Issue` and `Resolves`, and relation wildcards on `CommitWithAuthor` and `Author`. Represent unknown project membership and source mapping changes conservatively, and treat wildcard as a typed alternative to a literal. Wildcards can increase invalidation fanout. Unproven narrow guards can miss a new contributor to an old answer or witness. Generate from the registry and never from returned rows alone. M1’s relation set gives a starting schema, without an implemented guard generator.

Alen proposes and later generates guards. Abhishikth verifies logical entailment from each template, Arnold matches the same codec, and Antony reviews tenant/policy separation. Approve the key schema jointly and test empty matches, source ambiguity, join changes and per-tenant isolation against oracle deltas. [C-09](tide-shared-contracts-proposed-v1.md#c-09--logical-guards-and-key-kinds)

### O-12 · Written guard-matching rule (exact keys, wildcards, old/new/None)

R2 asks Arnold and Alen to agree matching for exact keys, wildcards, and event images. TIDE distinguishes absent images from incomplete information and specifies old/new matching. [T §6.3, §8.2, §9]

**Accept with amendments.** First require tenant and relation equality. Match typed exact field equality or a relation wildcard against existing images. Update uses old OR new, delete old, insert new. Explicitly absent images match nothing. Unknown/incomplete or incompatible images trigger broader relation/tenant invalidation. A matcher using only new values misses rows that leave a scope. Treating unknown as absent can preserve a stale exact record. Broad invalidation increases work but keeps the proof conservative. No matcher exists in the research evaluator today.

Arnold specifies and later implements matching. Alen signs parity with guard generation and owns the I4 property tests. Abhishikth reviews field semantics and Antony reviews tenant enforcement. Arnold and Alen approve matching behavior. Test old/new moves, deletion and insertion, schema drift, duplicated images and absent-vs-unknown. [C-11](tide-shared-contracts-proposed-v1.md#c-11--change-events-matching-invalidation)

### O-13 · Transaction ownership across A1/A2/A3 (nesting)

R2 proposes that A1 reuse A3’s supplied transaction, and leaves open whether A1 may create one when called without context. TIDE sketches A1 opening a serialized transaction and A3 calling it within one, with atomic mutation and invalidation required. [T §7 I6, §8.1–8.3, M §17.1]

**Accept with amendments.** One store-provided unit of work controls each physical read/write transaction. Antony’s A3 coordinates authenticated acquisition, validation and dispatch. Alen’s A1 builds from an explicit immutable read view, with no implicit begin or commit. Arnold’s A2 writes versions and marks affected bundles in one transaction. A separate application wrapper may compose A1 for standalone tests. Implicit nesting risks divergent snapshots and deadlock or commit ambiguity, and holding a lock through model/network calls magnifies that cost. The current core reads in-memory snapshots and establishes no production isolation.

Arnold proposes the transaction semantics and Antony approves dispatch ordering with Arnold. Alen reviews compile context and cancellation. Test concurrent mutation versus read and install, rollback, actor cancellation and revocation before dispatch. [C-04, C-16, C-17](tide-shared-contracts-proposed-v1.md#c-16--atomic-install-and-transaction-ownership)

### O-14 · Expiry boundary, unauthorized versions and boundary computation

R2 leaves the handling of hidden versions and boundary calculation open. TIDE requires examining potentially relevant facts beyond current visible results, using immediate expiry when a safe boundary cannot be computed. The master requires future-effective boundaries and fail-closed freshness. [T §6.3, §8.1, M §4.2]

**Accept with amendments.** Use the earliest provably safe future valid-time start or end for any relevant potential atom, including evidence changes, with internal trusted scope access and current policy fenced. Include hidden versions if needed to get a conservative lower bound. A visible-result-only minimum misses future insertions into an empty result and alternative witnesses that start later. Check `resolution_valid_at <= now < expiry`, and bypass reuse immediately if the proof is unavailable. Fixed valid-time requests keep their point with separate data/policy checks. Keep boundary metadata internal and evaluate timing leakage separately. The M1 fixed-point evaluator needs no expiry routine.

Alen proposes the algorithm and tests. Arnold certifies authorized internal read scope and underlying time metadata, Antony reviews leakage and dispatch, and Abhishikth verifies valid-time semantics. All four approve expiry rules. Test future-effective starts, exclusive ends, backwards clock steps, observable response sanitization and immediate expiry. [C-12](tide-shared-contracts-proposed-v1.md#c-12--internal-valid-time-expiry)

### O-15 · Outcome/status naming (`exact` + INSUFFICIENT_DATA… vs lower-case + `approximate`)

R2 notes different spellings in TIDE and the product master and leaves naming to Antony and Abhishikth. Both require exact empty to differ from missing data and public errors to avoid revealing restricted existence. [T §7 I7, §11.1, M §13]

**Accept with amendments.** Canonicalize lower-case machine statuses in the shared result codec. Existing core `exact`, `insufficient_data` and `unavailable`, plus binder `invalid_query`/`unsupported`, are the research contract. Put `denied`, `conflict` annotations and `approximate` handling in a separately versioned product mapping. Treating every incomplete result as empty produces misleading counts. Separate existence-sensitive errors could leak ACL scope. The adapter must sanitize scope details and define compatibility for the illustrative uppercase examples.

Antony owns public mappings and Abhishikth owns core states. They approve the translation, Arnold reviews coverage causes and Alen tests normalized oracle outcomes. Test exact zero, malformed/unsupported queries, uncertain evidence, outages and indistinguishability of restricted and absent objects at the approved boundary. [C-07, C-17](tide-shared-contracts-proposed-v1.md#c-07--fresh-evaluation-witnesses-and-outcomes)

### O-16 · Derivation of record dependencies in A1 (from witnesses or otherwise)

R2 assigns logical dependencies to Alen and indexing to Arnold, leaving derivation open. TIDE defines a fact-version index and separate predicate guards. The witness model retains alternative derivations. [T §6.3, §8.1–8.2, §11, M §4.1, §17.1]

**Accept with amendments.** Union the immutable fact versions from every authorized complete witness, including supporting provenance references where their change is otherwise untracked. Ensure scope, mapping, ACL and retention changes have explicit invalidation or fences. The existing `FactWitness` structure supplies input references. Dependencies on one chosen witness miss removal of an alternative, and a full scan dependency on every input could over-invalidate. Witness versions alone miss new matches, so combine them with C-09 guards. Dependency details remain private even when the answer is empty.

Alen owns the builder and Arnold owns indexing/change routing. Both approve dependency parity with Antony reviewing provenance permissions and Abhishikth reviewing canonical references. Test a changed source revision with unchanged projected result, inactive alternative removal and first matching insertion. [C-10](tide-shared-contracts-proposed-v1.md#c-10--record-dependencies)

### O-17 · Shared fixture input format for oracle and B0

R2 requires a common fixture and comparable outputs with abstention and source-scope completeness, and leaves the format open to Alen. The master requires the oracle to be independently implemented, including its own ACL logic. [T §10, §13.2, M §15.1, §17.1]

**Accept with amendments.** Use existing hand-labeled JSON as the seed for a neutral versioned fixture schema. Extend it with event order, relation/partition coverage, authenticated subject/role fixture data, policy and mapping epochs, and restart/replay inputs. Compare canonical outcome, rows/count, witness sets and read metadata independently. Existing `issue_examples.py` calls B0 and supplies test-shaped policies. It is a useful B0 reader, with shared implementation risks if reused as oracle parser or policy. Hand labels check semantics and do not prove general equivalence.

Alen proposes and implements the independent parser/oracle. Abhishikth reviews query and comparator shapes, Antony the independent ACL rules, and Arnold the event and coverage records. Alen and Abhishikth approve label/format changes. Enforce import independence and test coverage across all four templates and adversarial histories. [C-08](tide-shared-contracts-proposed-v1.md#c-08--independent-oracle-and-fixture-interchange)

### O-18 · How AEKOS records the TIDE version/commit

R2 leaves the release-recording process open to all four. The master requires a standalone TIDE package and a recorded release version/commit. [M §17.2, T §11.2, §13.2]

**Accept.** Record an immutable release manifest in the integration repository with the TIDE commit, artifact hash and shared/template schema compatibility. Record tested dependency versions with fixture and mapping digests in experiment manifests. The checkout’s documentation identifies the baseline, but the uncommitted research code has no distinct release SHA. A moving branch name or package version alone cannot reproduce the evaluator, ACL behavior or evidence. A directory split can preserve the same manifest scheme.

Abhishikth maintains research version compatibility, Antony owns product integration, Alen records benchmark artifacts and Arnold signs ledger compatibility. All four approve the released reference. Test a clean checkout and fixture replay plus intentional incompatible-version rejection before recording a release. [Reproducibility record](reproducibility.md)

### O-19 · Phase 1 baseline: verification and approval of candidate `3273f1d`

PD-4 identifies `3273f1d` as a candidate and requests verification and team approval. The master requires a frozen GraphRAG implementation, dependencies, model configuration and baseline commit. [M §2.2, §17.2, T §11.2, §13.1]

**Accept with amendments.** `3273f1dfa25c0db5ed42c546b0820fb247ffd94a` and `8bf84f9d887808e2a3824e33fcc71ffb70ecd69b` differ only by the two specification documents. Their `backend`, `frontend` and `docker` Git trees are identical. Keep the already tested `8bf84f9` for reproducible B1 references, record `3273f1d` as its code-identical parent, and let the team select the formal tag/reference. For a fair comparison, pin real model artifacts, dataset, provider settings and authorized scope. Keep the Phase 1 test workload isolated pending the existing legacy search exposure handoff.

All four approve the reference and any tag. Alen records the experiment controls, Abhishikth reviews baseline parity, Arnold checks data reproducibility, and Antony reviews isolation. No tag or source change results from this review. [Reproducibility record](reproducibility.md) · [Existing security handoff](phase1-security-handoff.md)

### O-20 · Final specification directory name and Markdown copy

PD-3 uses `docs/phase 2/` provisionally. The master names `docs/phase2/` and a maintained Markdown file, while both branches store the same two `.docx` blobs in `docs/phase 2/`. [M §19.3, r2 §2]

**Accept with amendments.** Keep the checked-in path during the review and resolve a canonical docs format in a separate decision. A Markdown derivative would aid diffs, but dual editable copies can silently diverge on ACL and algorithm rules. If the team moves paths or chooses Markdown as authority, record conversion provenance, verify text/table parity, and update links consistently. Document format carries no runtime or security guarantee. Normative drift can still affect implementation and tests.

Alen proposes the documentation workflow, Abhishikth reviews normative changes, and all four approve moving the canonical source. Test repository links, both document revisions, and any conversion’s parity, before changing the navigation. This review keeps the existing documents in place.

### O-21 · Store installation operation: signature and atomicity guarantee

R2 assigns a transactional install to Arnold while leaving its signature open. TIDE requires replacement of evidence, witnesses, and both indexes, removing old entries atomically in a consistent state. [T §8.1, §11, §7 I6, M §4.1, §17.1]

**Accept with amendments.** Propose `install(context, expected_view_fence, draft) -> installed | bypassed | stale | unavailable`. Atomically compare tenant, epoch, policy, scope/retention and mapping/schema stamps with the draft’s view, then replace the bundle, witnesses and postings in one write. A generic upsert or separate index registration can leave orphaned postings and invalidate the guard-cover proof. A stale draft never installs. A3 can serve a certified fresh result only under its own dispatch rules. The standalone evaluator builds no storage drafts yet.

Arnold owns the install API. Alen approves inputs and evidence preservation. Antony reviews fence interaction with revocation and dispatch. Abhishikth reviews key and schema. Test rollback, crashes, concurrent builds and A2 updates, exactly-once replacement and old-posting removal. [C-16](tide-shared-contracts-proposed-v1.md#c-16--atomic-install-and-transaction-ownership)

### O-22 · Shared-type list, defining modules and shared-type version identifier

PD-6 keeps canonical type ownership with Abhishikth and gives Alen the evidence/guard proposal. R2 leaves type names, location and version open. [M §17.1, T §11.2, §14.1]

**Accept with amendments.** Approve one versioned external contract over `model.py`, `issue_model.py`, `issue_snapshot.py` and evaluator result records. Preserve compatible imports through a facade where useful. Existing split modules are compatible with one semantic owner. Requiring every Python type to live in one file adds coupling without improving wire compatibility. A separate fixture codec keeps oracle independence. Store, policy and compiler versions may evolve internally while their public contracts stay pinned.

Abhishikth proposes type inventory and version scheme. Alen proposes bundle, witness and guard fields. Arnold reviews persistence. Antony reviews principal/policy and result exposure. All four approve incompatible changes. Test wire round trips, stale version refusal, import DAG and lossless mapping of temporal/source metadata. [Common shared rules](tide-shared-contracts-proposed-v1.md#common-rules)

### O-23 · Mapping of roles to principals (role membership semantics for `A(u,f,p)`)

R2 explicitly leaves role mapping open and gives Antony ownership. TIDE specifies tenant equality, default deny, explicit deny precedence, and resource-level ACLs with tenant roles. The master delegates ACL semantics to Antony and atomic persistence to Arnold. [T §6.2, §11, M §5.1, §17.1]

**Requires further investigation.** Current fresh evaluation consumes an epoch-pinned `ReadPolicy` and test fixtures with explicit resources. Product role rows alone supply insufficient evidence of connector-side grants or epoch consistency. Propose tenant-bound roles from a committed membership snapshot, explicit deny overriding any grant, default deny for unbound identities, and epoch increment on membership or grant changes. Defer hierarchy, group reconciliation and upstream precedence until Antony reviews source-policy cases. An implicit inherited/global role could broaden visibility and produce false exact results under both B0 and the oracle.

Antony specifies membership, reconciliation, failure and revocation. Arnold signs atomic persistence and epoch updates. Alen implements fixture ACL independently and Antony reviews it. Abhishikth reviews evaluator integration. Test role removal/grant, competing principal/role entries, cross-tenant role names, stale upstream identity, historical reads with current policy, and pre-dispatch revocation. [C-06](tide-shared-contracts-proposed-v1.md#c-06--authorization-view-and-revocation)

### O-24 · Representation of observed-time facts

R2 notes that TIDE requires observed-time labeling while its illustrative tuple omits a field. It asks Abhishikth and Arnold to define the representation. [T §6.1, §7 I7, M §4.1]

**Already satisfied by existing implementation — research scope.** The core uses explicit `TimeBasis.EFFECTIVE` or `TimeBasis.OBSERVED`. Keep that discriminator in the shared codec and preserve observation timestamp/provenance independently in the source ledger. An effective-time claim needs known domain boundaries. Reusing ingestion/observation time as `valid_from` without basis invents history. An authorized observation that can affect the answer causes incomplete-data abstention. Denied observations leave logical results unchanged. No current materialized result gains freshness from this label alone.

Abhishikth owns the type, Arnold adopts it in the persistence and fixture codecs, Antony reviews hidden evidence behavior, and Alen tests both levels independently. Abhishikth and Arnold approve the representation before adapter rollout, with all four approving incompatible type changes. Test historical abstention, late arrival, equivalent UTC times, and authorized vs denied observations. [C-02, C-05](tide-shared-contracts-proposed-v1.md#c-02--identity-fact-versions-and-source-provenance)

## Reconciliation of the eight M1.3 decisions

The M1.4 user brief accepted these research semantics with conditions. R2’s OPEN register predates their implementation. Production connector profiles and shared adoption remain subject to review. The table distinguishes a real interface amendment from a research decision that is already in use. [M1.3 decision register and M1.4 record](m1-semantic-decisions.md)

| Decision | Agreement or gap in r2 | Resolution, migration and required regression |
| --- | --- | --- |
| **M1.3-01 · Identity and scope** | R2 relies on a registry but leaves relation and join keys open (O-1, O-11). Source-instance identity and GitHub PR exclusion are absent from the proposed shared types. | Adopt tenant, provider, source instance and native identity with repository context for commits. Product connector names/keys remain aliases and need a verified mapping. Apply the same codec in the ledger, witnesses, guards and fixture inputs. Test identical native IDs across tenants and provider installations, project moves, alias changes and PR exclusion. |
| **M1.3-02 · Open status** | PD-5’s parameterized issue fixtures agree with explicit workflow mapping. R2 has no concrete synthetic enum or mapping-version identity (O-2, O-4). | Use pinned `OPEN` membership via a native Jira workflow or GitHub state mapping. A fixture may contain different native tokens while preserving the same canonical set. Pin mapping digests and effective/known intervals in evaluation and future keys. Test renamed labels, changing workflows and old-version replay. |
| **M1.3-03 · High priority** | R2 avoids hard-coding unspecified priorities. The standalone semantics now admit `HIGH` and `CRITICAL` under synthetic profiles. | Keep the approved synthetic set and require actual native priority IDs/schemes before certifying production. GitHub’s current transformed issue data lacks priority. Do not infer urgency from labels without a reviewed scheme. Test unmapped priority, source with no priority support, definite non-matches and List/Count parity. |
| **M1.3-04 · Unknown values and coverage** | Both require abstention and exact empty only for covered scope (O-7, O-15, O-17). R2’s `require_complete_scope` does not capture all query atoms, undecidable visible fields or how scope diagnostics interact with denied records. | Define authorized, query- and point-bound coverage under C-05. Preserve distinct unresolved states and abort only when a visible undecidable candidate can affect the answer or its completeness. Require downstream consumers to distinguish data uncertainty from service failure. Test empty vs incomplete, missing join partitions, definite exclusions and hidden corrupt/unknown facts. |
| **M1.3-05 · Temporal lifecycle** | R2 agrees on bitemporal reads, notes the observed-time schema gap (O-24) and leaves expiry (O-14) open. Reopening semantics are unexpressed in its relation proposal. | Publish `TimeBasis` and replay closure/reopening/reclosure through ledger versions and effective episode intervals. Require current policy for historical reads. Add `NOW` expiry only under the later guarded contract. Test exclusive boundaries, observation vs effective claims, late correction, reopen/reclosure and future boundary races. |
| **M1.3-06 · Resolution evidence** | R2 explicitly rejects mere issue mentions but leaves link schema open (O-1). It does not specify provider events or separate source attribution from fix success. | Admit verified commit-specific closure or approved attestations with immutable source references. Phase 1 associative edges and bare PR closure need explicit provider attribution before becoming `Resolves`. Test issue mention, association, manual/PR closure, valid source event, and wrong commit/source instance. |
| **M1.3-07 · Resolver joins and result semantics** | R2 leaves joins and projection open (O-1 and O-5). A source’s author or contribution identity alone would omit an issue ACL check. | Publish the scoped `Issue → Resolves → CommitWithAuthor → Author` join, canonical pair projection, primary author role and all witness vectors. Migrate adapter output and fixture schema to the same fields rather than importing B0. Test alternative derivations, missing anchors or authors, source-qualified account IDs and duplicate paths. |
| **M1.3-08 · Authorization** | R2 matches default deny, tenant restrictions and epoch checks, and separates oracle ACL ownership. O-3 and O-23 leave resource binding and roles open. R2’s `authorized_snapshot` needs compatibility rules with the current per-resource callback. | Keep one policy contract, with optional prefiltering under the same pinned semantics. Require all supporting provenance and witness resources. Evaluate integrity failures after scoped visibility, and recheck before dispatch. Add tests for denied vs unavailable, grant/revoke, derived counts/evidence, cross-tenant source versions and dispatch race. |

## Conflict register and proposed amendments

| Conflict or omission | Reconciliation and migration gate |
| --- | --- |
| **RC-01 · Baseline vs oracle** | `B0` remains the fresh comparator and performance baseline. Alen’s independent oracle is the acceptance reference. Add import independence and separate result manifests before AT01. [TIDE-ADR-01, O-17] |
| **RC-02 · Registry vs draft OPEN scope** | M1.4 already established research v1 across all templates. Publish it to the team with test data and immutable mapping pins. Keep PD-5 as an implementation sequence, with all four included in AT01. [TIDE-ADR-05, O-1–O-6, O-24] |
| **RC-03 · Schema ownership and evidence representation** | Canonical shared types belong to Abhishikth, evidence construction to Alen, storage to Arnold and public projection to Antony. Preserve lossless complete witnesses and metadata through proposed C-07/C-13. Reconcile physical tables before later implementation. [TIDE-ADR-03, O-7, O-8, O-22] |
| **RC-04 · A1/A3 transaction overlap** | Draft A1’s implicit begin option conflicts with a caller-provided A3 view. Resolve through Arnold’s explicit context and fenced atomic installation. Document which epoch the operation linearizes at and test rollback, concurrent mutation and revocation. [O-13, O-21] |
| **RC-05 · Scope certification and ACL prefilter** | A prefetched authorized snapshot and the current `ReadPolicy` implementation need the same observable semantics. Store certifies the bound point and reachable coverage. Policy independently determines eligible facts and outcomes. Do not derive authorization from a coverage flag or expose hidden partition diagnostics. Certify parties’ holds and dispatch revalidation before product exposure. [O-3, O-15, O-23] |
| **RC-06 · Cache key completeness** | The TIDE sketch mentions `template_version` but the registry uses version `1` across four names. Include `template_id` with version and scoped params. A mapping change can invalidate results without a fact event. Pin semantic mapping in key/fence and retain policy as an independently validated epoch. Version the codec before later installs. [T §6.3, O-2, O-4, O-7] |
| **RC-07 · Guards and temporal expiry** | Guard every atom, including negative space in an empty result or missing join. Atom coverage includes potential new witnesses, not only changed row IDs. Define old/new/unknown matching. Include temporal boundaries and independently route mapping/scope/retention/policy changes. Joint guard and matcher property tests are required before reuse. [O-11, O-12, O-14, O-16] |
| **RC-08 · Candidate baseline and docs path** | Executable trees agree for `3273f1d` and `8bf84f9`. Pick a formal baseline tag and version manifest separately. Retain `docs/phase 2/` during review and avoid competing authoritative copies. [O-18–O-20] |

## Ownership and integration dependencies

The governing allocation is the master’s §17–17.2. Alen’s r2 §4.1 is consistent on principal module ownership and narrower than the master on product work. Review responsibilities below preserve primary ownership while assigning each handoff one producer. Later stage names describe boundaries only.

| Component | Primary owner | Reviewers and integration dependencies |
| --- | --- | --- |
| Canonical shared types and versioned interface registry | Abhishikth | Alen proposes evidence/guard fields. Arnold checks durable representations. Antony checks security and API compatibility. All four sign incompatible changes. |
| Typed query language, workflow classification semantics, B0 exact evaluator | Abhishikth | Arnold supplies normalized source manifests and snapshots. Antony owns ACL semantics. Alen owns independent results. |
| Temporal fact ledger, event ordering/replay, source-instance registry and snapshots | Arnold | Abhishikth owns input semantics. Antony reviews tenant and policy persistence. Alen supplies replay fixtures. |
| Coverage certification and source watermarks | Arnold | Abhishikth declares required atoms and scopes. Antony checks hidden-scope reporting. Alen verifies corpus completeness and empty cases independently. |
| Evidence construction, complete witness representation behavior, A1 compilation | Alen | Shared fields belong to Abhishikth. Arnold persists rows and postings. Antony consumes authorized evidence and reviews citations. |
| Logical guard generation and temporal expiry specification | Alen | Arnold reviews normalized event fields and implements matcher. Abhishikth validates guard entailment. Antony reviews metadata exposure. |
| Materialization storage, indexes and atomic install | Arnold | Alen provides logical drafts and complete registrations. Antony validates read fences. Abhishikth owns key semantics. |
| Record/predicate dependency index, event matching and A2 invalidation | Arnold | Alen verifies I4 with the independent oracle. Antony owns policy and revocation signals. |
| A4 workload-aware admission and controls | Abhishikth | Alen benchmarks and accounts for workload/evidence size. Arnold enforces capacity. Antony reviews quotas and isolation. |
| Authorization, tenant identity and role mapping | Antony | Arnold persists policy versions and changes atomically. Abhishikth consumes the policy port. Alen implements fixture ACL independently. |
| A3 resolver, product dispatch-time reauthorization and secure API | Antony | Arnold supplies a read/transaction port. Alen supplies A1. Abhishikth supplies B0 and typed results. |
| Independent correctness oracle and hand-labeled reference fixtures | Alen | Abhishikth reviews query semantics, Arnold reviews event/coverage invariants, Antony reviews oracle ACL independently. |
| Benchmark infrastructure and reproducibility | Alen | Abhishikth defines research controls and reports, Arnold checks data/ledger costs, Antony checks dataset authorization and logging. |
| Adaptive retrieval planner/orchestrator | Abhishikth | Alen supplies retrieval and modality adapters. Arnold supplies authoritative graph/data services. Antony reviews authorization. |
| Multimodal extraction, indexing and TIDE-MM | Alen | Arnold supplies artifact storage/graph projection. Antony reviews ingest/preview authorization. Abhishikth consumes outputs in reasoning. |
| Multimodal reasoning and local model orchestration | Abhishikth | Alen supplies versioned artifacts and evidence. Antony reviews model dispatch and access. |
| Agent runtime and permitted workflow reasoning | Abhishikth | Antony owns identity, approval checks, secure tool execution and dispatch boundaries. Arnold supplies authorized data interfaces. Alen supplies artifact adapters. |

**Overlap resolved by boundary.** Alen’s evidence behavior uses Abhishikth’s shared types. Arnold owns durability and Antony owns release of evidence. A1 requests a write through the store. A2 owns changes and invalidation. A3 coordinates serving, without implementing ledger or policy persistence. A4 supplies a later decision hook, while Arnold owns enforcement of hard limits. This keeps the dependency graph one-way. A3 may compose A1 and B0, while neither imports the product resolver. The compiler does not embed the store or policy implementation. Arnold’s store must not import Alen’s generator to interpret its output. Both import the versioned shared descriptors. The oracle imports neither side. [Proposed producer/consumer contracts](tide-shared-contracts-proposed-v1.md)

**Gaps to close explicitly.** Arnold owns coverage production, Abhishikth owns what complete evaluation requires, and Antony owns how coverage-related failures appear outside the trusted boundary. Antony owns dispatch revalidation, and Arnold supplies the authoritative fence. Alen leads the neutral fixture format and comparator. Abhishikth reviews compatibility with B0. Product approvals and agent execution stay separate from the runtime’s construction of a proposed workflow. All four should record this split before integrating implementations.

## Research and correctness review

Let `V(q,t,s,u,p)` denote the query’s complete authorized candidate facts at valid time `t`, committed transaction epoch `s`, tenant/principal `u`, and current policy epoch `p`. The fresh result is `R = Eval(q, V)`, with complete alternative witnesses. AT01 compares status, rows/count, and normalized witnesses, including each source version. Snapshot identity and other contextual stamps are checked separately. The accepted M1.4 set and join construction remains the definition for these fixtures and is a starting baseline for later optimized comparisons.

| Property | Evidence or proof obligation |
| --- | --- |
| Fresh soundness, completeness and temporal consistency | Given complete certified inputs, valid intervals and a pinned policy, every returned atom is valid, known and authorized. The reference scan/grouping and indexed join enumerate every qualifying fact or product of atoms. Stable inputs make List/Count parity follow from one membership grouping. Tests cover boundaries, reclosure, epoch selection, explicit source attribution and alternate witnesses. Production certification and concurrency remain unverified. |
| Authorization non-interference | The evaluator excludes denied facts and provenance before data-dependent conflicts and result decisions. Current tests cover hidden unknowns, hidden version conflicts, revoked witnesses and cross-tenant joins. This is conditional logical non-interference for a certified query scope and fixed policy view. Scope/status sanitization, role reconciliation, dispatch linearization, storage isolation and timing leakage need independent review and tests. An exact result may become unauthorized after evaluation. |
| Evidence completeness | Rows are authorized disjunctions of complete witnesses, each a conjunction of its atoms. Test equality of all alternatives and provenance. Removing an alternative can change evidence even when the row remains. A hard resource limit may bypass reuse or withhold certification, without truncating proofs and labeling the result exact. |
| Dependency completeness and invalidation | For a fixed versioned query, a mutation that changes a result or witness must affect a query atom, relevant temporal boundary, or scope, mapping, policy or retention stamp. Register necessary per-atom predicates before reuse, including the empty case, and prove every potentially result-changing event matches old/new or conservative fallback. Record indexes cover existing supports and help find changed witnesses. Broad invalidation is conservative and can reduce efficiency. No guard completeness or recovery result has been established by the M1 tests. |
| Snapshot isolation and concurrency | Base case compiles and publishes results with their indexes in one consistent validated view. Advance only with atomic data-change and invalidation commits and reliable event ordering. At install and use, prove snapshot/fence compatibility. A3 seals against current policy/time so a revoke during evaluation blocks dispatch or triggers a new evaluation. Test install races, rollback, crashes, recovery, expiry/clock changes, restore and ACL revocation. SQLite and later production stores must demonstrate their own transaction semantics. |
| Workload-aware materialization | TIDE’s net-benefit expression is a hypothesis about measured workload costs. Record build, validation, repair, misses and bytes over a replay window. Compare no-cache B0 and bounded controls before attributing speedup to A4. Stronger guard selectivity can trade planning time or indexing cost for fewer invalidations. Cache policy affects cost, while exactness depends on eligibility and freshness invariants. |
| Complexity | Fresh membership is expected linear scan and grouping before policy lookups and sorts. Resolver cost is output-sensitive to joins and complete witnesses. Later compilation adds guard generation, expiry, indexing and registration. Matching may be proportional to postings for a fixed key scheme, with relation-wide fallback touching many bundles. A hit still checks context, witnesses and serialization. SQLite plans, byte costs and lock contention remain empirical. |
| Reproducibility and independence | Pin code, configuration, dataset/provenance hashes, policy/mapping revisions, seed, dependency and model/environment manifests, cold/warm states and fallback. Use independent fixture parsing and policy logic, hand-labeled cases plus generated adversarial corpora, and compare every replay prefix. B0 alone can share mistakes with future optimization. A zero-mismatch regression run establishes support for its exercised cases. |

**Conditional equivalence argument for later execution.** An initial admitted bundle is correct if it came from the certified `R` at its compiled point and its complete dependencies were installed atomically. For the induction step, changes that can affect relevant atoms or witnesses intersect a guard or conservative fallback. This follows only under a validated event/guard coverage contract. A2 atomically invalidates such records. Time transitions and changes to policy or certified scope are gated separately. A3 reuses only an eligible bundle or calls fresh evaluation and revalidates authorization before dispatch. This yields an equivalence obligation relative to the authoritative ledger. Independent fixtures, replay, concurrency and crash tests still need to establish the assumptions. No proof of v0.1 implementation, worst-case speedup, production-scale confidentiality, or research novelty follows from the draft or this review. [T §7–9, §13, M §15–16]

## Required changes, gates and open research questions

1. **Publish the M1 contract candidate.** Keep current evaluator behavior. Align neutral fixture output and type versions with C-01–C-08 and document the independent parser and source-profile rules. Review the four templates together. A move to a façade or schema codec should preserve present research behavior and has a separate compatibility review.
2. **Run fresh end-to-end acceptance.** Arnold implements the authoritative lifecycle ledger, atomic point and coverage read, and policy persistence. Antony implements current-policy pinning, output status mapping and pre-dispatch validation. Alen builds the independent oracle and drives hand-verified and adversarial comparisons, including moves, hidden data, grant/revoke, late events and alternative witnesses. Abhishikth reviews divergence in the declared semantics. Team/source owners must approve live source mappings and attestable closure events. The existing legacy knowledge-route remediation is a product release issue distinct from this research fixture gate. [M1 acceptance checklist](m1-acceptance.md) · [Phase 1 security handoff](phase1-security-handoff.md)
3. **Resolve later contract risks before scheduling implementation.** Decide which guard predicates can be safely specialized, the initial transaction/concurrency model, expiry for `NOW`, explicit dependency routing for independently changing provenance, and the state/key/install schemas. Determine safe coverage after source retention or failed replay, the policy role precedence and reevaluation model, byte/entry accounting, admissible workloads, and whether any measurable advantage survives strong controls. Assign proofs and tests to the named owners, with no implied M2 approval.
4. **Record approval status and release identity.** Capture individual review decisions for O-1 through O-24, sign incompatible shared changes as a four-member decision, adopt the neutral fixture and package boundary, and agree the baseline tag/release manifest. Keep proposed guard, budget and A4 contracts outside current M1 implementation.

## Verification performed

- Research suite with `python -m pytest -q --strict-config --strict-markers tide-research/tests` passed **106** tests using the workspace Python runtime.
- Backend regressions using isolated SQLite passed **166** tests. The run reported one existing Starlette/httpx deprecation warning.
- Read-only Git comparisons found no source delta between current Phase 1 backend/Docker and `8bf84f9` and proved `3273f1d` and `8bf84f9` share backend, frontend and Docker trees. The inspected r2 reference and both specifications were identified by Git object. Local research implementation changes were preserved. The review produced documentation only.
