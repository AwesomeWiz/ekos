# Production A1 evidence compiler · interface proposal (A1-M0)

**Status: proposal for review. Nothing here is approved, implemented or enabled.** This document proposes the production A1 interface that the [shared contract closure](shared-contract-closure.md) asks the team to confirm ("Confirm the proposed A1 output boundary and joint replay criteria"). It adds no code. Installation stays disabled. It does not change any template version, frozen AT01 fixture, B0 behaviour, A2 schema or the independent oracle. Every name introduced below is a proposal until Abhishikth, Arnold and Antony record approve or amend against the decision register in §12.

Owner: Alen (TIDE §8.1 and master assignment). Base: `phase-2-integration` at `6fbac888da671e3535b29e716212ff568d08255a`.

**Revision r1.** Changes from r0:
* The canonical encoding uses ASCII escapes, and lone surrogates, and any other surrogate code point, are rejected (§5.2).
* The decision register separates Alen's recommendations from owner decisions (§12).
* A-9 is stated not to resolve P-14 (§9.1).
* The reader's row categories and certification requirements are listed (§9.7).
* A1-M1 is gated on owner approval (§13).

The four provisional C-09 membership guards are unchanged, and installation remains disabled.

## 1. Sources and precedence

| Source | What this proposal takes from it |
|---|---|
| [Closure candidate 1](shared-contract-closure.md) § "A1 interface and C-17" | The boundary `compile(bound_query, certified_view, policy_pin, native_B0_result, limits)`, complete draft or typed refusal, key and bundle identity, completeness, dependencies, limits, the four membership guards and the acceptance sequence |
| [Proposed shared contracts v1](tide-shared-contracts-proposed-v1.md) C-01, C-04 to C-07, C-09 to C-17 | Field sets for the bound query, read context, coverage, authorization, B0 output, guards, record dependencies, expiry, bundle, key, budget, install and dispatch |
| [Registry v1 and decisions](team-contracts-v1.md) | Per-template partitions, support and minimum guards. P-14 and P-17 remain open |
| TIDE §8.1 pseudocode | Superseded in shape by the closure and C-16: A1 does not read, open a transaction or install (decision A-1) |
| Existing code | `templates.bind_query`, `store.Fence` and `snapshot_and_fence`, B0 result types, `dependencies.LogicalGuard`, `maintenance.EvidenceDraft` and `Maintenance.install` |

Where the closure and C-14 differ (key fields), this proposal follows the closure and records the difference as decision A-2.

## 2. Position in the request path

```text
A3 binds query (C-01) ─► reader.snapshot_and_fence (one read view) ─► policy pin (C-06)
        ─► B0 evaluate (C-07) ─► A1 compile  ─► [install: DISABLED in this revision] ─► A3 seal (C-17)
```

A1 is a pure function of its five arguments.

* It performs no ledger read, transaction, commit, network call or wall-clock read. The only callback it uses is `policy_pin.authorize`, plus the deadline clock supplied in `limits`.
* It never evaluates the query, never discovers rows and never changes a B0 answer. It converts one exact B0 result into a complete, canonical, self-describing draft, or it refuses.
* Its authorization recheck is a consistency check between the result and the pin. It is not the release authorization. A3 must still reauthorize at its seal point (C-17).
* A refusal is internal. A3 then returns the fresh certified result or withholds, exactly as today.

## 3. Proposed `compile()` interface

Proposed location for later milestones: `tide-research/tide/compiler.py`, the module that the TIDE repository layout reserves for "evidence and guard generation". This revision creates no such file.

```python
def compile(
    bound_query: BoundQuery,                    # tide.templates.BoundQuery (existing)
    certified_view: CertifiedView,              # proposed, §3.2
    policy_pin: PolicyPin,                      # proposed protocol, §3.3 (Antony)
    native_b0_result: ExactResult | IssueResult,  # existing B0 types, including EvaluationFailure
    limits: CompileLimits,                      # proposed, §3.4
) -> CompiledEvidence | CompileRefusal: ...     # proposed, §§4 and 8
```

No exception escapes for any input-dependent condition. Unexpected internal errors become `CompileRefusal(category="internal_error")`, which fails closed.

### 3.1 `bound_query`

This is the existing `ServiceOwnersQuery | OpenHighPriorityQuery | CountOpenHighPriorityQuery | IssueResolversQuery`, produced only by `bind_query`. Template version 1 only. It must equal `certified_view.snapshot.covered_query` and `native_b0_result.query`, compared with `==` (otherwise `binding_mismatch`). Any other template or version gives `unsupported_template`.

### 3.2 `CertifiedView` (proposed, frozen)

| Field | Type | Rule |
|---|---|---|
| `snapshot` | `Snapshot \| IssueSnapshot` | Returned by the **same** `snapshot_and_fence` call as `fence`. Never assembled from two reads |
| `fence` | `tide.store.Fence` | `tenant`, `lineage_id`, `data_epoch`, `policy_epoch`, `coverage_generation`, `mapping_generation` captured in that view |
| `valid_selector` | `"fixed"` or `"now"` | Request mode (C-04). This revision compiles `"fixed"` only |
| `known_selector` | `"fixed"` or `"latest"` | Request mode (C-04). This revision compiles `"fixed"` only |
| `requested_mapping` | `MappingIdentity \| None` | The caller's independently resolved pin. Required for List and Count, and must be `None` for the other two templates |

Validation: `snapshot.tenant == fence.tenant`, a well-formed `snapshot.snapshot_id` that equals `native_b0_result.snapshot_id`, `snapshot.point == native_b0_result.point` and `snapshot.point.known_epoch <= snapshot.committed_epoch`. Ownership requires `snapshot.complete is True`. List and Count require `issue` in `covered_relations`. Resolvers require all four relations. A failure gives `uncertified_view` or `binding_mismatch`. The certificates A1 will require are listed in §9.7. The view does not yet expose certificate identities per partition (decisions R-5 and R-8), so until it does, these flags are the only certification evidence available.

### 3.3 `PolicyPin` (proposed protocol, owned by Antony)

| Member | Type | Today |
|---|---|---|
| `context` | `AuthorizationContext` (principal and policy epoch) | `PinnedRead.context` exists |
| `authority_lineage` | non-empty opaque string identifying the policy publisher's history | **Missing.** The closure notes that "the production resolver has no such durable policy identity" (decision N-1) |
| `resource_universe` | `None` (principal-wide) or `frozenset[str]` of trusted resource IDs the evaluation was restricted to | `PinnedRead.exact(..., scope=)` takes a scope, but the pin does not carry it (decision N-2) |
| `authorize(context, resources, facts)` | returns `bool`; raises `ReadUnavailable` when authority is not current | `PinnedRead.authorize` exists |

Validation:

* `policy_pin.context == native_b0_result.authorization`, and `context.policy_epoch == fence.policy_epoch`. A mismatch gives `authority_mismatch`.
* `context.principal.tenant == fence.tenant`, which also gives `authority_mismatch` when it fails.
* A missing or empty lineage gives `authority_mismatch`. Until N-1 is delivered, every production compile therefore refuses. That is intended while installation is disabled. Tests use a controlled pin double only.

### 3.4 `CompileLimits` (proposed, frozen)

Every field is required and is a positive `int`; booleans are rejected. There are no defaults: numeric budgets are a later decision (C-15).

| Field | Bounds |
|---|---|
| `max_view_facts` | `len(snapshot.facts)`, the candidate work A1 may index |
| `max_rows` | distinct output rows |
| `max_proofs` | proof groups (alternative witnesses) across all rows |
| `max_atoms` | atoms across all proofs |
| `max_postings` | record dependencies plus guards plus witness slots plus ACL resources |
| `max_encoded_bytes` | Bytes of the ASCII-escaped canonical payload plus the canonical metadata (§§5.2, 6) |
| `deadline` | `Deadline(at_ns: int, clock: Callable[[], int])`, a caller-supplied monotonic clock. Checked between stages |

Memory is bounded through `max_view_facts` and `max_atoms`. Python cannot meter peak memory exactly in process, so the benchmark harness measures it separately (decision A-11).

## 4. Output: `CompiledEvidence` (proposed, frozen)

| Field | Type | Content |
|---|---|---|
| `draft` | `tide.maintenance.EvidenceDraft` (existing) | Storage projection, §4.1 |
| `metadata` | `EvidenceMetadata` | Complete versioned record, §6 |
| `installable` | `Literal[False]` | Always `False` in this revision. A1 never calls `Maintenance.install`. See §11 |

### 4.1 Filling the existing `EvidenceDraft`

| `EvidenceDraft` field | Value |
|---|---|
| `tenant` | `fence.tenant` |
| `canonical_key` | The full canonical key string (§5), not its digest. `Maintenance.lookup` compares this column by equality |
| `result` | The canonical payload object (§6.1), including every proof group |
| `witnesses` | One `(row_id, witness_id, FactReference)` per atom. `row_id` is the canonical row identity (§6.1). `witness_id` is `"<proof_index>:<role>"`, where `proof_index` is the 0-based position in the row's canonical proof order (decision R-3) |
| `record_dependencies` | Sorted union of the `FactReference` of every atom across all alternatives (C-10) |
| `guards` | The C-09 guards of §9.4, which are never empty |
| `compile_epoch` | `fence.data_epoch`, as existing A2 tests use (decision R-4) |

`EvidenceDraft` alone loses source versions, atom roles, coverage, mapping, policy lineage, expiry and the digest. The metadata in §6 carries them. Storing it requires Arnold's schema decision (R-1). This loss is why installation cannot be enabled yet.

## 5. Canonical identity and key encoding

### 5.1 Canonical key (`a1-key-v0`)

The key identifies the bound request, not the answer.

| Field | Value |
|---|---|
| `key_schema` | `"a1-key-v0"` |
| `tenant` | `fence.tenant` |
| `principal_id` | `policy_pin.context.principal.principal_id`. No cross-principal reuse (C-14) |
| `resource_universe` | `null` (principal-wide) or a sorted unique array of resource IDs |
| `template`, `template_version` | e.g. `"issue_resolvers"`, `1` |
| `params` | Object with exactly the registered parameter, e.g. `{"project_id": "jira:demo:project:100"}` |
| `valid_selector` | `{"mode": "fixed", "valid_at": "<UTC>"}`, or `{"mode": "now"}` (refused in this revision) |
| `known_selector` | `{"mode": "fixed", "known_epoch": <int>}`, or `{"mode": "latest"}` (refused in this revision) |
| `mapping` | `{"scope", "revision", "digest"}` for List and Count, otherwise `null` |
| `data_lineage` | `fence.lineage_id` |
| `authority_lineage` | `policy_pin.authority_lineage` |

Compared with C-14, this adds `resource_universe`, the mapping digest and both lineages, as the closure requires (decision A-2). The policy epoch, coverage and mapping generations, resolved point and snapshot are deliberately **not** in the key. They belong to the bundle identity (§6.2) and are checked when the evidence is used.

### 5.2 Encoding rules (`a1-codec-v0`)

* **ASCII-escaped canonical JSON (decision A-3).** Every byte sequence used for identity or a digest (the canonical key, `key_digest`, the payload and the metadata) is produced exactly as Python's `json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)` produces it, then encoded as ASCII. The output therefore contains only bytes 0x20–0x7E:
  * Object keys are sorted by the code points of the **unescaped** key strings.
  * `"` and `\` are written `\"` and `\\`. Newline, carriage return, tab, backspace and form feed use their short escapes (`\n`, `\r`, `\t`, `\b`, `\f`). Every other code point below U+0020, and every code point from U+007F upward, is written `\u` plus four **lowercase** hex digits.
  * Code points above U+FFFF are written as a UTF-16 surrogate-pair escape, for example U+1F600 becomes `\ud83d\ude00`.
  * `/` is not escaped.
  * Example: `{"id":"caf\u00e9"}`.
  * This matches the C-08 v2 proposal and the workflow-mapping digest. It deliberately differs from `store_codec.canonical`, which writes non-ASCII characters literally and is used for ledger storage, not identity.
* **Lone surrogates, and every other surrogate code point, are rejected.** Before encoding, A1 scans every decoded string that enters the key, payload or metadata. A string containing **any** code point in U+D800–U+DFFF is refused with `invalid_input`, and nothing is encoded. Such code points are never Unicode scalar values.
  * This covers lone surrogates, such as `"\ud800"`.
  * It also covers two surrogate code points stored side by side. In Python, `"\ud83d\ude00"` is a two-code-point string distinct from `"\U0001F600"`, yet ASCII escaping writes both as `\ud83d\ude00`. Accepting it would let two distinct identifiers share one key. This was verified on CPython 3.13.
  * A genuine character above U+FFFF contains no surrogate code point before encoding, so it is accepted and written as a pair escape.
  * Reason: `validate_identifier` currently accepts surrogate code points. Under the literal encoding, `canonical(...).encode("utf-8")` raises on them. Whether `validate_identifier` itself should reject them is a separate question for Abhishikth (A-3).
* Identifiers are opaque strings, kept code point for code point: no case folding, Unicode normalization or alias resolution. For example, `"café"` (U+00E9) and `"cafe"` followed by U+0301 remain distinct keys. Entities use their `EntityId.token`.
* Instants are UTC and always written `YYYY-MM-DDTHH:MM:SS.ffffffZ`, with six fractional digits. A naive datetime is rejected.
* Integers are JSON integers. Booleans are never accepted as integers. No floats, NaN or infinities appear anywhere.
* Every array has a defined order. A set is written as an array of unique elements sorted by their canonical encoding. Ordered sequences, such as the atoms of a resolver path, keep their semantic order.
* Absent optional values are `null`. Object keys are never omitted.
* Digest: lowercase hex SHA-256 of the canonical ASCII bytes.

### 5.3 Key digest and equality

`key_digest = sha256(canonical_key)` is an index value only. Equality always compares the full key (C-14). The existing `evidence_id` keeps 128 bits of SHA-256 over tenant and key. `Maintenance.install` deletes by `evidence_id` without comparing `canonical_key`, which conflicts with C-14 (decision R-2).

## 6. Evidence bundle and metadata schema

### 6.1 Canonical payload (`draft.result` and `metadata.payload`)

| Template | Payload |
|---|---|
| `service_owners` | `{"status":"exact","template":…,"rows":[{"row_id":"<owner_id>","owner_id":…,"proofs":[[atom]]…}]}` |
| `open_high_priority` | `{"status":"exact","template":…,"rows":[{"row_id":"<issue token>","issue_id":…,"proofs":[[atom]]…}]}` |
| `count_open_high_priority` | Same `rows` as List over the identical universe, plus `"visible_count": <int>`, which must equal `len(rows)` |
| `issue_resolvers` | `{"status":"exact","template":…,"rows":[{"row_id":"<commit token>\u001f<author token>","commit_id":…,"author_id":…,"proofs":[[issue, resolves, commit_with_author, author]]…}]}` |

An atom is `{"role", "fact": {"fact_id", "version"}, "source": {"source_id", "version", "resource_id"}, "additional_sources": [...], "required_resources": [...]}`. It has these properties:

* Roles are `ownership`, `issue`, or the resolver order `issue`, `resolves`, `commit_with_author`, `author`, which is B0's `ResolverWitness` order (decision A-7).
* Rows are sorted by `row_id` in code-point order. Proofs within a row are sorted by their canonical encoding. Atoms keep role order.
* Every distinct proof is kept. An identical proof appearing twice in one row gives `inconsistent_result`; A1 never collapses it silently.
* An exact empty result has `"rows": []` (and `"visible_count": 0` for Count). It still carries guards and coverage dependencies.

### 6.2 `EvidenceMetadata` (`a1-evidence-metadata-v0`)

| Field | Content |
|---|---|
| `schema_version` | `"a1-evidence-metadata-v0"` |
| `compiler_revision` | Opaque string fixed per release, e.g. `"a1/0.1.0"` (decision A-10) |
| `key`, `key_digest` | §5 |
| `bundle_identity` | `{"point": {"valid_at", "known_epoch"}, "snapshot_id", "committed_epoch", "generation_vector": {"lineage_id", "data_epoch", "policy_epoch", "coverage_generation", "mapping_generation"}, "compiler_revision"}` |
| `payload` | §6.1 |
| `dependencies` | §9.3 |
| `guards` | §9.4, as an array of `{"relation", "key_kind", "key_value"}` |
| `expiry` | §9.5 |
| `accounting` | `{"accounting_version": "a1-accounting-v0", "view_facts", "rows", "proofs", "atoms", "postings", "encoded_bytes"}` |
| `digest` | SHA-256 of the canonical metadata with the `digest` field removed. It covers the payload and every proof group |

## 7. Processing stages

Stages run in this fixed order, and the first failing stage decides the refusal. This ordering is internal to A1 and does not settle the public P-17 order.

1. Input types and limits.
2. Template and temporal mode.
3. Result status: a failure gives `not_exact`.
4. Binding consistency of query, tenant, point, snapshot, mapping and authority.
5. View certification.
6. Proof normalization and completeness (§9.1).
7. Atom reauthorization (§9.2).
8. Dependencies and guards.
9. Expiry.
10. Canonical encoding, accounting and limits.
11. Digest and output.

The deadline is checked between stages.

## 8. Typed refusals

`CompileRefusal{category, stage, detail}`. `detail` is internal diagnostic text. It must never reach a public response, log line visible to users, citation or cache record (C-17, P-17).

| Category | Raised when |
|---|---|
| `invalid_input` | Wrong argument type; malformed or missing limits; any string in the key, payload or metadata containing a surrogate code point, lone or paired (§5.2) |
| `unsupported_template` | Template or version outside registry v1 |
| `unsupported_temporal_mode` | `valid_selector` is `now` or `known_selector` is `latest` (until C-12, §9.5) |
| `not_exact` | B0 returned `insufficient_data` or `unavailable`. A1 never compiles a failure |
| `binding_mismatch` | Query, tenant, point, snapshot ID or mapping disagree between inputs |
| `authority_mismatch` | Pin context differs from the result's authorization; epoch differs from the fence; lineage missing or foreign |
| `authority_unavailable` | `authorize` raised or returned a non-boolean during the recheck |
| `uncertified_view` | Snapshot not complete for the required relations, or a committed-epoch violation |
| `unknown_support` | An atom names a fact version absent from the view, or its source data differs from the fact |
| `inconsistent_result` | Duplicate row or proof, count not equal to rows, wrong relation for a role, broken join, or an atom that does not match its row or query |
| `unauthorized_support` | An atom fails reauthorization. A1 never filters, because filtering would change the answer |
| `over_limit` | Any `CompileLimits` bound exceeded (the dimension goes in `detail`). Nothing is truncated or partly returned |
| `deadline_exceeded` | Deadline reached between stages |
| `internal_error` | Any unexpected exception (fail closed) |

## 9. Rules

### 9.1 Completeness (preservation, not discovery)

A1 guarantees that nothing between B0 and the draft is lost or altered. Whether B0 found every qualifying row is the responsibility of B0 and certification, and the independent oracle judges it in tests. Checks:

* Every B0 row and every one of its witnesses becomes exactly one row and one proof. No row lacks a proof.
* Count: `visible_count` is an `int` (not `bool`) and equals the number of evidence rows.
* Every atom's `FactReference` resolves to exactly one fact in `snapshot.facts`, in the same tenant. The atom's source and additional sources equal that fact's `witness()`.
* Structure, without semantic rejudgement:
  * ownership atoms have the query's `service_id` and the row's `owner_id`;
  * membership atoms are issue facts whose `issue_id` is the row's. Decision A-9 recommends also asserting `project_id == P` and `time_basis == effective`;
  * resolver paths join issue, resolves, commit and author on equal identifiers, with the queried issue and the row's commit and author.

**The A-9 check does not resolve P-14.** P-14 asks whether an effective assertion that places the same issue in another project Q:
* leaves the issue in P (interpretation A, B0's current behaviour), or
* makes the result `insufficient_data` (interpretation B, the independent oracle's provisional default).

The A-9 check only inspects atoms that B0 has already placed in an exact result. Under both interpretations every such atom is an effective assertion in P. Under B, the conflicting case is never exact, so A1 never receives it. The check therefore passes and fails on exactly the same inputs whichever interpretation is adopted:
* it neither encodes nor implies a choice between A and B;
* it does not change B0, the reader, the oracle or any expectation;
* the P-14 decision stays with all four owners;
* both P-14 regression cases are kept, and the A-versus-B differences seen in joint replay remain versioned regressions, not A1 defects.

### 9.2 Authorization

For each atom, `policy_pin.authorize(context, required_resources(fact), {fact.key})` must return `True`. `required_resources` is the fact's own resource, its source resource, its additional resources and its additional sources' resources: the existing `tide.resolver.required_resources` definition. Its home in shared types is decision N-3. When `resource_universe` is set, every required resource must lie inside it. The recheck proves that the result is consistent with the pin. It does not authorize release (decision N-4).

### 9.3 Dependencies

| Field | Content |
|---|---|
| `records` | Union of atom `FactReference` values across all alternatives (C-10) |
| `sources` | Union of every `SourceReference` (`source_id`, `version`, `resource_id`), including additional sources |
| `acl_resources` | Union of `required_resources` over all atoms |
| `coverage` | Every certificate required by §9.7 for the template, each bound to `coverage_generation` and, once R-5 and R-8 are delivered, to its certificate identity, transaction-time watermark and valid-time interval |
| `mapping` | `{"scope", "revision", "digest"}` for List and Count. It must equal both `requested_mapping` and `result.mapping`, otherwise `binding_mismatch` |
| `policy` | `{"authority_lineage", "policy_epoch", "resource_universe"}` |

Absent matches, such as rows that do not exist yet, are covered by the guards in §9.4, never by record dependencies.

### 9.4 Guards (C-09, all provisional, preserved in full)

Guards are generated from the template and its bound parameters only, never from observed rows. Tenant binding stays outside `LogicalGuard`, as `maintenance` already does. Each is a `LogicalGuard(relation, key_kind, key_value)`.

| Template | Guards emitted |
|---|---|
| `service_owners(S)` | `(ownership, service_id, S)` |
| `open_high_priority(P)` and `count_open_high_priority(P)` | `(issue, project_id, P)` · `(issue, project_id, <unscoped>)` · `(issue, @time_basis, observed)` · `(issue, *, *)` |
| `issue_resolvers(I)` | `(issue, issue_id, I)` · `(resolves, issue_id, I)` · `(commit_with_author, *, *)` · `(author, *, *)` |

* All four membership guards are kept, including the relation wildcard `issue.*`, although it subsumes the other three and over-invalidates. The closure records the three-key alternative as experimental. A wildcard is removed only after targeted-guard completeness is formally established and all four owners approve.
* The resolver wildcards also cover join partners that are currently missing.
* Mapping, coverage and policy changes are fenced by their generations, not by guards.
* A guard match never grants authorization.

### 9.5 Temporal expiry (C-12)

* Fixed `valid_at` and fixed `known_epoch`: `{"mode": "fixed", "next_boundary": null}`. There is no elapsed-time expiry, but policy, coverage, mapping and dirty-state checks still apply when the evidence is used.
* `now` and `latest`: refused (`unsupported_temporal_mode`). A sound bound needs the earliest relevant start or end over every candidate, including currently absent and denied ones. A1 has no trusted candidate read for that, and valid-time certification is still open (R-8). The closure says: "Refuse latest reuse without a proven boundary."

### 9.6 Resource accounting

`encoded_bytes` is the byte length of the ASCII-escaped canonical payload plus the canonical metadata. `postings` is the number of witness slots plus record dependencies plus guards plus ACL resources. These are logical measures. Actual retained bytes, including SQLite indexes and transient replacement, are measured by storage (C-15, decision R-7). An oversized result is refused as a whole, and A3 may still return the fresh certified answer.

### 9.7 Reader row categories and certification requirements (R-5, R-8)

An exact answer is only as complete as the certified universe it was read from. The tables below list, from the code at the base commit, every category of row the certified readers return, what B0 does with it, and what certifies it today. The "Required certificate" column is Alen's recommendation, awaiting Arnold's and Abhishikth's approval. It is not an approved contract.

**Filters common to every reader** (`ReadView.versions` and `membership_candidates`):
* A version is returned only if its transaction interval contains `known_epoch` (`tx_from <= s < tx_to`).
* An **effective** version is returned only if its valid interval contains `valid_at` (`valid_from <= t < valid_to`).
* An **observed** version is returned at every valid time.
* A request whose `known_epoch` exceeds the view head raises `LedgerUnavailable`.

**`service_owners(S)`.** The reader is `versions(("ownership",), k1=S)` and certifies `ownership/S` (C-05 `Snapshot.complete`).

| # | Rows returned | B0 use | Certified today | Required certificate |
|---|---|---|---|---|
| O1 | Effective ownership versions for service S | One row per visible owner, each version a separate proof | `ownership/S` | `ownership/S`, with a valid-time interval containing `t` |
| O2 | Observed ownership versions for S | Any visible one gives `insufficient_data` | `ownership/S` | `ownership/S` (transaction time only) |

**`open_high_priority(P)` and `count_open_high_priority(P)`.**
* Reader: `membership_candidates(P)`, whose SQL is `relation = 'issue' AND (k2 = P OR k2 IS NULL OR time_basis = 'observed')`. Here `k2` is the project token. The SQL has no source-instance or record-kind filter.
* B0 candidate filter: `record_kind is ISSUE`, the issue's source instance equals P's, and the project is P or none, or the basis is observed.
* The reader certifies only `issue/P`.

| # | Rows returned | B0 use | Certified today | Required certificate |
|---|---|---|---|---|
| M1 | Effective issue rows, project P | If the row's mapping revision differs from the pinned one, `insufficient_data`. Otherwise it supports the issue when status maps to OPEN and priority to HIGH or CRITICAL; it excludes the issue when either maps to a non-qualifying value; and it gives `insufficient_data` when either is unknown or unmapped | `issue/P` | `issue/P`, with a valid-time interval containing `t` |
| M2 | Observed issue rows, project P | Any visible one gives `insufficient_data` | `issue/P` | `issue/P` (transaction time) |
| M3 | Effective issue rows with no project | With a matching mapping revision and a status or priority that maps to a non-qualifying value, the issue is excluded. In every other case `insufficient_data`, because the project is not P | **None** | `issue/<unscoped>` of P's source instance, with a valid-time interval containing `t` |
| M4 | Observed issue rows with no project | Any visible one gives `insufficient_data` | **None** | `issue/<unscoped>` of P's source instance |
| M5 | Observed issue rows in another project Q of P's source instance | Any visible one gives `insufficient_data` | **None** | `issue/Q` for every project Q of P's source instance, or one whole-relation certificate for that instance |
| M6 | Effective issue rows in another project Q | **Not returned** by the reader | — | None under interpretation A. Under interpretation B the reader would have to return them, and their partitions would need certificates. This depends on P-14 and is not decided here |
| M7 | Observed or project-less rows of another source instance | Returned by the SQL, then dropped by B0's source filter | — | None |
| M8 | Non-ISSUE record kinds that match the SQL | Returned, then dropped by B0 | — | None |

**`issue_resolvers(I)`.**
* Reader: `versions` over all four relations with no key filter.
* It certifies `issue/I`, `resolves/I`, `commit_with_author/*` and `author/*`.
* If `issue/I` itself is not certified, the reader accepts instead that every row it *found* for I lies in a certified partition (its project or `<unscoped>`).

| # | Rows returned | B0 use | Certified today | Required certificate |
|---|---|---|---|---|
| R1 | Issue rows for I, in any project and either basis | Roots. If none are visible, the result is exact empty | `issue/I`, or the fallback | `issue/I`, or every issue partition of I's source instance, including `<unscoped>`. The fallback proves only the partitions of rows already found. It cannot exclude a separate assertion for I in an uncertified partition |
| R2 | Resolves rows for I | Links | `resolves/I` | `resolves/I`, with valid time |
| R3 | Commit-with-author rows of linked commits | Commits. A missing author gives `insufficient_data` | `commit_with_author/*` | `commit_with_author/*` of the commit source instances, with valid time. This also proves missing join partners absent |
| R4 | Author rows of those commits' authors | Authors | `author/*` | `author/*`, with valid time |
| R5 | All other rows of the four relations | Ignored | — | None |

On any complete resolver path, an observed atom gives `insufficient_data`, and one fact appearing in two relations gives `unavailable`.

**What every required certificate must bind** (recommendation, following the closure's registry conditions):
* tenant and **source instance**;
* relation and partition key;
* transaction-time watermark covering `known_epoch`;
* **valid-time interval**, covering `t` for every effective category (O1, M1, M3, R1–R4). Observed categories need transaction time only, because the reader ignores valid time for them;
* lifecycle completeness: moves, deletions, closure and reopen;
* for membership, mapping authority;
* reconciliation generation.

Further rules:
* Expired, incomplete or stale certificates never prove emptiness.
* A missed move decertifies both the old and the new partition over the affected valid-time range.
* For NOW (R-8, later), the valid-time interval must cover `[t, expiry)`.

**Findings for R-5:**
1. The `coverage` and `scope_partitions` tables are keyed by `(tenant, relation, partition_key)` with no source instance. Project tokens are source-qualified, but `<unscoped>` and `*` are not: one scope of one source instance owns each of them per tenant. Two connectors (for example Jira and GitHub) cannot each certify their own project-less issues.
2. The current issue reader does not check M3, M4 or M5 partitions.

**What A1 does.** Once R-5 is delivered:
* the view exposes `coverage_ref`, the exact certificates it relied on;
* A1 records them as coverage dependencies;
* A1 refuses `uncertified_view` if any required certificate is missing.

Until then, with installation disabled, A1 checks only the flags described in §3.2. This is a known gap, recorded here rather than hidden. Once the requirement is enforced, List and Count over the current fixtures will be refused until the M3–M5 certificates exist. That is the intended conservative outcome. A1 v0 refuses NOW and LATEST (§9.5).

## 10. Independence from the TIDE oracle

* Production A1 imports only the standard library and shared `tide.*` types. It never imports `tide_oracle`, `tide-oracle/tests`, `at01_harness` or any oracle builder. A static test in `tide-research` will assert this in A1-M2.
* The oracle stays unchanged and keeps its own independence suite. Neither side's output feeds the other at runtime.
* Comparison happens only in tests, at the edges, through a `python -I` subprocess on neutral packets, as `test_policy_replay_v2.py` already does.
* The same person owns both the oracle and A1, so correlated errors are a risk. Mitigations:
  * write A1 from this document and the B0 types, never from oracle code;
  * get review from another owner;
  * use differential and mutation testing against hand-labelled cases.

## 11. Installation: disabled

`CompiledEvidence.installable` is always `False`, and A1 never calls `Maintenance.install`. Enabling installation needs all of the following, recorded as a separate decision:

* R-1 (metadata storage), R-2 (key equality on install) and R-6 (fence covers key schema and compiler revision);
* N-1 (lineage-bearing pin);
* A-2 and A-3 (key and codec);
* a passing joint replay (J-1) on every template.

## 12. Decision register

**How to read this register.**
* **Recommendation** is Alen's proposal. Alen has endorsed it for submission, but it is **not** a team decision or an approved contract.
* **Owner decision** stays `Awaiting` until the named owners reply **approve** or **amend**. For an amendment, give one distinguishing case.
* Only a recorded owner decision changes the contract. As of r1, **no row is decided**.
* "Gates" marks a row that must be decided before the named milestone can start (§13).

| ID | Approving owners | Question | Recommendation (Alen, not approved) | Owner decision | Gates |
|---|---|---|---|---|---|
| A-1 | Abhishikth, all four | Does the closure boundary supersede the TIDE §8.1 pseudocode, so that A1 neither reads, transacts nor installs? | Yes (§2) | Awaiting | A1-M1 |
| A-2 | Abhishikth, Antony | Key fields: C-14 or the closure set? | Closure set (§5.1): C-14 plus `resource_universe`, mapping digest, data lineage and authority lineage | Awaiting | A1-M1 |
| A-3 | Abhishikth | Canonical encoding and invalid strings | ASCII-escaped canonical JSON for every identity and digest byte sequence; any surrogate code point, lone or paired, refused with `invalid_input`, because paired ones would collide with characters above U+FFFF (§5.2). Competing reading: literal UTF-8, as in `store_codec.canonical`. Separate question: should `validate_identifier` reject non-scalar code points? | Awaiting | A1-M1 |
| A-4 | Abhishikth | Instant format | Six-digit microseconds, `Z` suffix | Awaiting | A1-M1 |
| A-5 | Abhishikth | Payload shape | §6.1. Count uses `rows` plus `visible_count` (B0 calls the rows `evidence`) | Awaiting | A1-M3 |
| A-6 | Abhishikth | Ordering | Rows by `row_id` code point; proofs by canonical encoding | Awaiting | A1-M3 |
| A-7 | Abhishikth | Atom role names | Relation names, in B0 resolver order | Awaiting | A1-M3 |
| A-8 | Abhishikth, Antony | Refusal categories and their status | §8. All internal. P-17 public ordering unaffected | Awaiting | A1-M2 |
| A-9 | All four (P-14 owners) | Should A1 assert that membership atoms are effective assertions in P? | Yes, as a structural check. It **does not resolve P-14** (§9.1): it accepts and rejects the same inputs under interpretation A and B, and P-14 and both regressions stay open | Awaiting | A1-M3 |
| A-10 | Abhishikth | Compiler revision and schema version strings | `a1-key-v0`, `a1-codec-v0`, `a1-evidence-metadata-v0`, `a1-accounting-v0`; compiler revision `a1/<semver>` (§6.2) | Awaiting | A1-M1 |
| A-11 | Abhishikth, Arnold | Memory bound | Proxy limits in process; peak memory measured in the benchmark | Awaiting | A1-M5 |
| R-1 | Arnold, Abhishikth | Where `EvidenceMetadata` is stored | One metadata column plus its digest, verified on read. Reuse also checks lineage, compiler revision and expiry. Separate tables only if measurements require them | Awaiting | Installation |
| R-2 | Arnold | `install` and `evict` delete by a truncated `evidence_id` without comparing keys | Compare the stored `canonical_key` inside the writer transaction. A mismatch writes nothing (C-14) | Awaiting | Installation |
| R-3 | Arnold | Meaning of `(row_id, witness_id)` in witness slots | §4.1 | Awaiting | A1-M3 |
| R-4 | Arnold | `compile_epoch` | `fence.data_epoch`, as A2 tests use, rather than the view head | Awaiting | A1-M3 |
| R-5 | Arnold, Abhishikth | Coverage certificates for the reader's universe | §9.7: certify every category the reader returns and B0 uses (including M3–M5 and the R1 fallback gap); source-instance-qualified partitions; `coverage_ref` exposed by the view | Awaiting | A1-M4, Installation |
| R-6 | Arnold | Fence scope | Add key schema and compiler revision to the install fence (C-16) | Awaiting | Installation |
| R-7 | Arnold | Byte accounting | Measure actual retained bytes, including indexes, instead of the 64-byte posting estimate | Awaiting | A4 work |
| R-8 | Arnold | Valid-time certification | Certificates carry a valid-time interval covering `t` for effective categories (§9.7). NOW and LATEST stay refused until it exists | Awaiting | A1-M6 (NOW/LATEST) |
| R-9 | Arnold | Wildcard vocabulary | `key_kind` `*` with `key_value` `*` for relation wildcards, as in `test_closure_controls.py` | Awaiting | A1-M4 |
| N-1 | Antony, Arnold | Durable authority lineage on the pin | A lineage minted by the policy publisher, stored with the policy epoch in one writer transaction, rotated on restore and on any non-continuous publication. Competing reading: reuse the ledger lineage. Without it A1 refuses | Awaiting | A1-M1 (key field) |
| N-2 | Antony | Definition of `resource_universe` | The trusted task scope passed to the pinned evaluation, or `null` when principal-wide | Awaiting | A1-M1 (key field) |
| N-3 | Antony, Abhishikth | Home of `required_resources` | Shared model types, so that A1 does not import A3 internals | Awaiting | A1-M3 |
| N-4 | Antony | Is A1's recheck a consistency check only? | Yes. Release authorization stays at the A3 seal | Awaiting | A1-M3 |
| N-5 | Antony | Public handling of refusals | Fresh certified fallback or a generic withheld response; never expose the refusal detail | Awaiting | Installation |
| J-1 | All four | Joint replay criteria | The closure sequence, judged independently at the actual sealed point. Hits, fresh fallbacks, withholds, failed installs and mismatches are recorded separately | Awaiting | A1-M7 |
| J-2 | All four | Membership guards | Keep all four provisional guards, including `issue.*`. The three-key alternative stays experimental | Awaiting (guards retained meanwhile) | — |
| J-3 | All four | Enabling installation | Only after the §11 conditions are met | Awaiting (installation disabled meanwhile) | Installation |

## 13. Milestone gate for A1-M1

A1-M1 (canonical key, codec and digest) does **not** start until the relevant owners have recorded a decision on every row marked "A1-M1" in §12:

| Row | What it fixes | Approving owners |
|---|---|---|
| A-1 | The A1 boundary | All four |
| A-2 | Key fields | Abhishikth, Antony |
| A-3 | Encoding and surrogate handling | Abhishikth |
| A-4 | Instant format | Abhishikth |
| A-10 | Schema and codec version names | Abhishikth |
| N-1 | Authority lineage, a key field | Antony, Arnold |
| N-2 | `resource_universe`, a key field | Antony |

If an owner amends a row, this proposal is revised first, and A1-M1 follows the amended text. Later milestones are gated by the rows marked against them. Installation remains disabled until J-3 is decided, and all four provisional C-09 guards remain in force throughout.

## 14. Planned acceptance tests (later milestones, not run here)

| Milestone | Tests |
|---|---|
| A1-M1 key and codec | ASCII escaping vectors (non-ASCII, characters above U+FFFF, control characters); refusal of lone and paired surrogate code points, including `"\ud83d\ude00"` versus `"\U0001F600"`; `"café"` versus `"cafe" + U+0301` stay distinct; two templates sharing version 1; identical IDs across tenants; equivalent parameter serialization; fixed versus dynamic selectors; mapping revision and digest; lineage change; digest collision handled by full-key equality; byte stability |
| A1-M2 admission and refusals | One test per refusal category; stage precedence; no exception escapes; static check against oracle imports |
| A1-M3 proofs and authorization | Every alternative kept; duplicate proof refused; count equals rows; empty results; unknown fact version; source mismatch; denied provenance on one atom; outage during the recheck; universe narrowing |
| A1-M4 guards and dependencies | Guard set per template, including empty results and missing join partners; union of records, sources and ACL resources across alternatives; mapping binding |
| A1-M5 limits | Each bound at limit and at limit plus one; deadline; never a partial output |
| A1-M6 expiry | Fixed mode only; NOW and LATEST refused |
| A1-M7 joint replay | Duplicate deliveries, proof withdrawal, empty joins, expiry, overflow and concurrent writes against independent D4 judgments, with the oracle run as a separate process |

Regression rules:

* The 94 frozen AT01 checkpoints and their expectations stay byte-identical.
* Cases for amended contracts, such as P-14 under interpretations A and B, go in new, separately versioned fixtures. They never edit v1.
* The independent oracle and its isolation checks are not modified.
