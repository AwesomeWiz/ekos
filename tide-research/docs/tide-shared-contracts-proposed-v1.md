# TIDE shared contracts · proposed v1

**Review proposal. Team approval pending.** This document reconciles Alen’s r2 draft at `01c79be002482911584753aad4b7839f8724b19b` with the M1.4 research implementation. The existing M1.4 approvals cover standalone research only. The proposed names below describe boundaries and data shapes. C-09 through C-17 describe later stages for contract review, without authorizing implementation. TIDE v1.0 governs exact-query correctness under the master specification’s conflict rule. Incompatible shared-type or query changes need all four members’ approval. [Architecture review](tide-architecture-review-r2.md) · [TIDE §6–8, §11](../../docs/phase%202/TIDE_Technical_Research_Specification_v1.0.docx) · [Master §1.1, §4, §17](../../docs/phase%202/AEKOS_Phase2_Master_Technical_Specification_v2.0.docx)

## Common rules

- Internal `v1` schema, template version, mapping revision/digest, event envelope version and fixture schema version are separate. A result’s full reproducibility identity includes the bound template and parameters, tenant and principal, valid/known selectors and resolved point, authorized scope and policy epoch, relevant mapping digest, and source/ledger read identity. Separate durable IDs from execution-context stamps. Domains and joins use source-instance-qualified native IDs and tenant equality. Adapters resolve aliases before binding.
- A read is exact over a certified synchronized scope of the authoritative ledger. UTC valid time and monotonic committed transaction epochs have independent half-open intervals. Historical transaction time still uses current policy. Candidate evidence, witnesses and supporting provenance require permission before a row is joined, projected or counted. A possible unknown that can affect the result or evidence yields `insufficient_data`. An exact empty result includes a certified scope and zero qualifying visible results.
- Shared records and narrow protocols sit below the evaluator, ledger, policy, compiler and resolver. Activity flows from a coordinator down to those interfaces. Ledger code takes typed write/read requests and owns commits. Policy code consumes authoritative policy views. A1 consumes evaluation and creates a draft. A2 consumes events and the index contracts. A3 composes read, policy and compilation ports. A4 receives cost-only admission inputs. Business modules do not import one another’s implementations through the shared types. The independent oracle consumes versioned neutral fixtures and has no dependency on `tide`, `backend`, or TIDE’s fixture adapter.

## Required for the fresh M1 gate

### C-01 · Query registry and validation

| Boundary | Contract |
| --- | --- |
| Producer → consumer, owner | Abhishikth’s `templates.bind_query` → B0, adapters, and later A1/A3. This is r2’s `validate_template_and_parameters`. |
| Input and preconditions | `QueryEnvelope{template, template_version, params}` with precisely the registered parameter. Ownership uses `service_id`, List and Count use `project_id`, and Resolvers uses `issue_id`. Trusted tenant, principal, selectors and mapping pin travel separately. |
| Output and invariants | `BoundQuery` is canonical, closed to registered templates, and round-trips. Membership scopes are source-qualified Jira projects or GitHub repositories and exclude PRs. Issue resolution uses the v1 four-atom registry. |
| Errors, versioning and tests | `invalid_query` for malformed supported input and `unsupported` for a missing template/version. Increment template version for incompatible predicates or output changes. Test round trips, malformed parameters, wrong kinds, alias lookups outside the binder, and independent version negotiation. |

### C-02 · Identity, fact versions and source provenance

| Boundary | Contract |
| --- | --- |
| Producer → consumer, owner | Arnold’s ledger/source mapping → B0, ACL evaluation, A1 and A2. Abhishikth owns shared identity types. Arnold owns minting and persistence. Antony reviews ACL resource binding. |
| Input and preconditions | Verified connector instance and native IDs, and versioned source assertions with trustworthy temporal basis. Normalize an explicit commit-specific closure or an approved attestation before creating `Resolves`. |
| Output and invariants | `EntityId{tenant, source_system, source_instance, kind, native_id, repository_id?}`, `FactReference{tenant, fact_id, version}`, `FactVersion{key, relation, typed_fields, valid_interval, tx_interval, time_basis, resource_id, source, additional_resources?, additional_sources?}`, and `SourceReference{source_id, immutable_version, resource_id}`. Commit repository is a native context qualifier. A logical fact has at most one effective version at a point. Alternative assertions have independent IDs. Typed captured views remain immutable. Close and split versions through ledger events. |
| Errors, versioning and tests | Reject structurally invalid assertions at the trusted ingestion boundary, quarantine unknown identity/history and withhold affected certification as appropriate. Use an explicit schema revision for identifiers and fact payloads. Test cross-installation and cross-tenant collisions, native-ID aliases, mixed provenance resources, exact duplicates, visible conflicts, source locators, and reopen/reclosure. |

### C-03 · Workflow mapping pin

| Boundary | Contract |
| --- | --- |
| Producer → consumer, owner | Arnold records source manifests → Abhishikth’s membership evaluator and Alen’s oracle fixtures. Abhishikth owns canonical enum semantics. Source owners approve actual source profiles. |
| Input and preconditions | Scope, native status and priority tokens, workflow/scheme identity, revision, effective and known intervals, and complete mapping payload. Caller resolves a trusted expected revision and content digest independently of the returned facts. |
| Output and invariants | `WorkflowMapping` with immutable contents, scope and digest. Research membership uses `OPEN` plus `HIGH` or `CRITICAL`. Preserve `missing`, `unknown`, `unmapped`, `unsupported` and `known` as distinct states. Replay pins the original mapping. The requested revision and digest also bind the scope. |
| Errors, versioning and tests | Missing or inapplicable mapping and undecidable visible membership produce `insufficient_data`. A mismatched pin or uncommitted metadata produces `unavailable`. Mapping manifests have their own immutable revisions. A changed canonical predicate requires a template version change. Test old/new replay, digest stability under equivalent map ordering, scope collisions and unverified source tokens. |

### C-04 · Read transaction, clocks and committed epochs

| Boundary | Contract |
| --- | --- |
| Producer → consumer, owner | Arnold’s read store → B0 callers and later A3. Antony owns authenticated request assembly. This covers `serialized_transaction`, `latest_data_epoch`, `resolve_transaction_time`, and A1’s clock resolution. |
| Input and preconditions | Verified tenant, `BoundQuery`, and temporal selectors. A trusted clock resolves valid `NOW` once per read. Store resolves `LATEST_KNOWN` against one committed view. Fixed history resolves to a real committed epoch or documented initial epoch. |
| Output and invariants | `ReadContext{tenant, snapshot_id, committed_epoch, valid_at_utc, known_epoch, valid_selector, known_selector}`. Facts, coverage and mapping come from the same captured view. Preserve selector mode even when two requests resolve to the same point. Snapshot ID is an opaque read identity, not evidence of atomicity by itself. No future or missing epoch can support exactness. |
| Errors, versioning and tests | Sanitize unavailable or mismatched read identities. Treat retention loss as incomplete scope as appropriate. Version the read port. Test fixed vs latest, clock boundaries, future/absent epochs, concurrent commit while reading, and restore lineage after rollback. |

### C-05 · Snapshot and coverage certification

| Boundary | Contract |
| --- | --- |
| Producer → consumer, owner | Arnold’s `SnapshotReader` / `IssueSnapshotReader` → evaluator and A1/A3. Antony reviews visibility of coverage outcomes. This implements r2’s `require_complete_scope`. |
| Input and preconditions | Bound query, independently resolved read point, required logical atoms, and authoritative source-scope watermarks. Resolver coverage includes reachable commit/author partitions and immutable provenance. Scope admission is independently authorized. |
| Output and invariants | Current Python ports use `Snapshot.complete` for ownership and `IssueSnapshot.covered_relations` for issues. Production certificate should attach `coverage_ref{tenant, query_scope, required_partitions, snapshot_id, point, completion, mapping_ref?}` to that view. Relation types alone do not establish completeness of all matching keys or snapshots. Empty scopes can be exact if the query’s authorized domain is fully certified. |
| Errors, versioning and tests | Gaps, identity uncertainty, missing provenance or observation-only history can leave scope incomplete. A failed read is `unavailable`. Raw coverage reasons, partition IDs and restricted existence stay internal. Version the shared certificate before adapter coupling. Test pagination, certified empty vs inaccessible or missing data, partial joins, cross-tenant watermark drift and scope generation invalidation. |

### C-06 · Authorization view and revocation

| Boundary | Contract |
| --- | --- |
| Producer → consumer, owner | Antony’s policy → B0/A1/A3 and public dispatch. Arnold persists policy transitions and tenant policy epochs atomically. Alen implements the oracle policy independently. This covers `current_policy_epoch` and `authorized_snapshot`. |
| Input and preconditions | Authenticate principal from trusted context, pin tenant policy view before any exact evaluation, and resolve every primary/support fact and provenance resource. Stored role provenance and mapping rules are a separate approval. |
| Output and invariants | `AuthorizationContext{Principal(tenant, principal_id), policy_epoch}` plus `ReadPolicy(context, resource_id) → bool` or typed policy failure. Optional `authorized_snapshot` is a producer-side optimization of the same semantics. A definitive resource deny excludes its atom and all dependent witnesses. A required indeterminate decision yields `unavailable` unless another required decision definitively excludes the atom. Historical data uses current ACL. Equal key or data epoch cannot imply still-authorized results. |
| Errors, versioning and tests | Fail closed on unreadable/mixed policy views, recheck before reuse and validate the policy again at dispatch. Version policy and role/subject mapping schemas. Test default deny, explicit denies, cross-tenant access, grant/revoke, hidden conflicts, supporting-source denial, outage vs denial, stale policy pin and dispatch race. Timing equivalence remains a separate question. |

### C-07 · Fresh evaluation, witnesses and outcomes

| Boundary | Contract |
| --- | --- |
| Producer → consumer, owner | Abhishikth’s B0 `evaluate` → A1, A3 fresh fallback and comparator. Alen reviews evidence representation. Antony owns outward status and source safety. This is r2’s `evaluate_exact`. |
| Input and preconditions | `BoundQuery`, certified `Snapshot` / `IssueSnapshot`, independently requested point and mapping identity when applicable, verified context and pinned read policy. Optional expected `snapshot_id` strengthens replay. A prefiltered adapter must preserve complete authorized candidate coverage. |
| Output and invariants | `Exact{query, point, snapshot_id, authorization_context, mapping?, rows_or_count, complete_witnesses}` or `Failure{status}`. A support atom is `FactWitness{FactReference, SourceReference, additional_sources?}`. Resolver witnesses are ordered `Issue → Resolves → CommitWithAuthor → Author` tuples. Keep every complete witness and sort distinct output rows deterministically. List/Count share membership and issue-keyed witnesses. Ownership retains distinct visible competing owners. |
| Errors, versioning and tests | Core uses `insufficient_data` or `unavailable` with no payload. Binder errors are separate. `denied`, `conflict` and `approximate` need explicit product mappings. Version output envelopes separately. Compare rows/count and all fact/source versions, hidden-fact behavior, witnessed counts, auth failures, and order independence. Public serialization uses only authorized source locators. |

### C-08 · Independent oracle and fixture interchange

| Boundary | Contract |
| --- | --- |
| Producer → consumer, owner | Alen’s fixture schema and independently implemented oracle → neutral comparator against B0 and later T0. Abhishikth reviews semantics, Antony reviews oracle ACL behavior, and Arnold reviews replay and scope inputs. |
| Input and preconditions | Versioned JSON/JSONL of facts/changes, trusted source identifiers, scope certification or explicit coverage loss, selectors/points, committed epochs, ordered temporal transitions, pinned mapping, independently specified ACL and policy epochs, and hand-labeled expectations. Record fixture and workload seeds, data hashes, software commit, dependency pins and environment. Preserve fixture policy from runtime modules. |
| Output and invariants | Plain status, canonical rows/count, complete alternative witnesses and applicable snapshot/mapping metadata. A comparator may call both engines at the edges. The oracle and its parser import neither evaluator nor its test loaders, ACL implementation, enum decisions, nor shared record classes. |
| Errors, versioning and tests | Unsupported fixture versions and missing required coverage are explicit. Review version or label changes with Abhishikth and agree migrations before replacing fixtures. Add static import checks and an isolated execution test, manually checked cases, then independent generated/adversarial cases for all four templates. Verify coverage, grants/revokes, late events, scoped absence, source revisions and hidden alternatives. |

## Deferred ports for guarded execution

### C-09 · Logical guards and key kinds

| Boundary | Contract |
| --- | --- |
| Producer → consumer, owner | Alen’s `conservative_guards(BoundQuery, tenant)` → Arnold’s guard index and A2. Abhishikth owns the versioned logical relation and field registry. |
| Input and preconditions | Canonical template and bound IDs. Key values must be necessary for any matching result or witness in that atom. No dependency on observed results. |
| Output and invariants | `LogicalGuard{tenant, relation, key_kind, exact_value \| explicit WILDCARD}`. Cover every atom even for exact zero, empty results or zero observed witnesses. Initial keys use `service_id` for ownership and `project_id` for Issue List/Count. Resolvers guard `Issue` and `Resolves` by `issue_id` and use relation wildcards on `CommitWithAuthor` and `Author`. A scope-unresolved candidate must escalate or match a conservative guard. |
| Errors, versioning and tests | Unknown schema or unsupported key kind prevents narrow installation. Tie `GuardSchemaVersion` to the relation registry, broad-invalidate/rebuild on incompatible changes. Test template coverage, empty results and future join witnesses. Alen’s mutation property tests compare old/new effects under the independent oracle. |

### C-10 · Record dependencies

| Boundary | Contract |
| --- | --- |
| Producer → consumer, owner | Alen’s witness/dependency builder → Arnold’s `RecordIndex` and A2. Antony reviews references that carry provenance and values. |
| Input and preconditions | Canonical exact rows and all complete witnesses. Include authorized supporting source/version references and any separately modeled dependencies. |
| Output and invariants | `RecordDependency{tenant, fact_id, version}` for every witness atom and union across alternatives. Where provenance, mapping or scope changes can occur independently of fact events, use typed dependency/invalidation events or a conservative version fence. Record dependencies supplement C-09. Equal projected row values can still have changed evidence. |
| Errors, versioning and tests | No installation when evidence/registration is incomplete. Version dependency record types. Test alternative witness removal, source-version change even with unchanged result IDs, and an empty result becoming nonempty. |

### C-11 · Change events, matching, invalidation

| Boundary | Contract |
| --- | --- |
| Producer → consumer, owner | Connector/event adapters and Antony’s policy changes → Arnold’s `apply(event)`, `guard_index.match` and record index → A3 reuse eligibility. Alen reviews matching parity. |
| Input and preconditions | `ChangeEvent{schema_version, tenant, event_id, source_instance, source_scope, source_sequence, operation, old_image, new_image, observed_at}`. Differentiate explicit absent image from unknown or incomplete image. Validate sequence and deduplicate. |
| Output and invariants | Atomic committed fact/policy/coverage change, indexes invalidated against old OR new values, and receipt with epoch and replay identity. Match exact guards by typed equality and wildcards by tenant and relation. Explicit absence matches nothing. Unknown uses relation or tenant invalidation. Update matches both images, deletion the old image, insertion the new image. Retention and policy changes advance the appropriate fence and purge evidence as required. |
| Errors, versioning and tests | Gaps rebuild/withhold affected coverage and disable reuse. Failures roll back atomically. Version the envelope and guard matcher agreement. Test source sequence gaps/replay, inserts into empty results, join-frontier changes, moves, deletes, schema drift, wildcard overlap, crashes and concurrent revocation. |

### C-12 · Internal valid-time expiry

| Boundary | Contract |
| --- | --- |
| Producer → consumer, owner | Alen’s `next_possible_boundary` using Arnold’s trusted candidate read → A1 evidence and A3 eligibility. Antony reviews isolation of metadata. |
| Input and preconditions | Bound query, valid-time mode, resolved `t`, transaction view `s`, relevant source/mapping scope and policy fence. Inspect potentially relevant valid starts and ends, including future and currently absent/denied candidates as needed for a conservative bound. |
| Output and invariants | Internal earliest safe `expires_at` for `NOW`. Reuse requires `resolution_valid_at <= current_valid_time < expires_at`. Evaluate fresh if time moves below the compiled instant or reaches expiry. Include outgoing support and future new derivations. If a bound cannot be justified, expire immediately. Fixed valid time retains freshness and policy checks without elapsed-time expiry. Fixed transaction-time cache reuse may be disabled initially. |
| Errors, versioning and tests | Clock, coverage or proof uncertainty bypasses reuse. The resolver may still evaluate a fresh certified query. Version expiry semantics with guard and temporal policy. Test empty-to-nonempty at a future start, exclusive ends, updates at the boundary, a backwards wall-clock step and unknown inputs. Expiry and denied-source details remain internal. |

### C-13 · Evidence bundle and state

| Boundary | Contract |
| --- | --- |
| Producer → consumer, owner | Alen’s A1 `build` and `compile` → Arnold’s evidence storage and Antony’s A3. Abhishikth owns canonical shared types. |
| Input and preconditions | Exact B0 result with all witnesses, read/coverage/auth context, and C-09 through C-12 metadata. Draft assembly runs against a supplied view. |
| Output and invariants | `EvidenceBundleDraft{schema_version, key, rows_or_count, complete_witnesses, compile_epoch, last_validated_epoch, policy_epoch, coverage_ref, expiry?, dependencies, guards, size}`. Store marks admitted records `READY` or `DIRTY`. Eligibility derives from time, coverage and policy separately. `last_validated_epoch` starts at compile epoch and advances only on explicit compatible validation. Keep valid-time point distinct from expiry. |
| Errors, versioning and tests | Incomplete, over-budget or stale drafts bypass installation. A certified fresh result can still be returned. Record `coverage_ref`, state and epochs in physical schema or a provably equivalent representation. Version records and lossless adapters. Test migrations, old entries, dirty-state rejection, duplicate rows/witnesses and full rebuild. |

### C-14 · Canonical materialization key

| Boundary | Contract |
| --- | --- |
| Producer → consumer, owner | Shared key definition from Abhishikth, constructed in A1/A3 → lookup and install by Arnold. Antony reviews isolation. |
| Input and output | `CanonicalKey{tenant, principal_id, template_id, template_version, canonical_params, valid_mode, fixed_t_or_null, tx_mode, fixed_s_or_null, semantic_mapping_ref?, key_schema_version}`. The key identifies the bound request. Store resolved point, current policy epoch, coverage and expiry on the record and validate at use. |
| Invariants | No cross-principal reuse for v0.1. Include template identity with its version, and define canonical equality before hashing. Distinct modes or mappings must remain distinct. Hash is an index key with equality checks. A policy epoch change requires reevaluation even when canonical equality holds. |
| Errors, versioning and tests | Unknown key codec or obsolete semantics bypasses/rebuilds. Version the canonical codec. Test collision handling, two templates with version `1`, same IDs across tenants, equivalent parameter serialization, fixed/dynamic selectors, and mapping revisions. |

### C-15 · Admission budget and research controls

| Boundary | Contract |
| --- | --- |
| Producer → consumer, owner | Alen’s `within_budget` measures complete evidence and index footprint. Arnold enforces configured ceilings during install. Abhishikth owns `admission_score` for later research. |
| Input and output | `BudgetConfig{bytes, entries, scope, accounting_version}` and `AdmissionInput{manifest_id, measured_costs, estimated_size, update_and_query_metrics}` → `InstallDecision{try_install \| bypass}`. Keep decision metadata internal. |
| Invariants | Oversized evidence is bypassed as a whole. Use B0 as the no-cache control. Benchmark bounded admit-on-eligible and LRU as explicit modes at the same accounting and resource limits. A4 and numerical budgets require a later decision. A favorable estimated score supplies no exactness guarantee. |
| Errors, versioning and tests | Missing or inconsistent budget/accounting disables install. Version experiment configuration and accounting rules. Test capacity boundary, contention, policy-denial parity across modes, replayable metrics and byte/entry accounting including indexes. |

### C-16 · Atomic install and transaction ownership

| Boundary | Contract |
| --- | --- |
| Producer → consumer, owner | Arnold’s store exposes `replace_bundle_and_indexes_atomically`. A3 orchestrates the read/dispatch context and A1 produces the draft. Arnold owns the physical unit of work. Antony owns resumption and dispatch on mismatch. |
| Input and output | `install(read_or_write_context, expected_view_fence, EvidenceBundleDraft) → installed \| bypassed \| stale \| unavailable`. Fence covers tenant, relevant committed epoch, policy, coverage, mapping/retention and key schema. A conservative tenant head comparison is sufficient initially. |
| Invariants | Supply context explicitly. A1 has no implicit nested begin or commit. A2 owns one event write through the store. Replace old evidence, witnesses, both indexes, size and state in one atomic write, including old postings. Recheck the fence on commit. A mismatch skips installation and any subsequent latest response must satisfy C-17. |
| Errors, versioning and tests | Partial writes roll back. Document portable transaction and fence semantics before exposing a store API version. Test concurrent compiles, event during install, stale results, exception/crash at each stage, rollback, and readers observing old or new complete sets. |

### C-17 · Resolution and authorized dispatch

| Boundary | Contract |
| --- | --- |
| Producer → consumer, owner | Antony’s A3 `resolve(request, principal)` and dispatch sealing → authorized API/evidence consumers. It composes Arnold’s view/store ports, Alen’s A1 draft, and Abhishikth’s B0. |
| Input and output | Authenticated request plus C-01 query, selectors and context policy → exact envelope or sanitized failure. Later cache reads require state, coverage, time, mapping, epochs and witness ACL checks. Cache miss/invalid record uses certified fresh evaluation. |
| Invariants | A pinned evaluation may become stale before dispatch. Recheck permission and relevant time/data/coverage stamps at an explicit seal point. Always report the actual sealed `t`, `s` and applicable scope. A replayed bundle may use that point only after equivalence has been established there. If any relevant stamp changed without proof of compatibility, re-evaluate under a new view or reject safely. Document the revocation linearization point for serialization or handoff, including before sending evidence to a model. |
| Errors, versioning and tests | Policy loss or expiry returns safe failure or re-evaluates. Avoid existence-sensitive errors, raw diagnostics, unauthorized citation details and cache metadata in ordinary responses. Version the API adapter’s status mapping. Test revocation between evaluation and send, queued dispatch, suppressed diagnostics, expiry race and compatibility with Phase 1 isolation. |

## Which work can run in parallel

Abhishikth can publish the v1 registry and stable fixture-facing result profile while Arnold builds a fixture-backed read adapter and then an atomic ledger adapter. Antony can build a pinned read policy and dispatch tests against the same records and review the oracle’s independently implemented ACL. Alen can implement the independent oracle against neutral fixtures and compare each output to B0 without waiting on cache types. Seal the M1 interface approvals and demonstrate AT01 before implementing guarded execution. Once its gates open, a shared versioned guard schema and event fixture corpus let Alen test generation, Arnold test matching and atomic writes, and Antony test reuse without circular dependencies. [Ownership and decision register](tide-architecture-review-r2.md#ownership-and-integration-dependencies)
