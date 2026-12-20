# Production A1 evidence compiler · interface proposal (A1-M0), revision r2

**Status: revised proposal (r2) for team review. Nothing here is approved, implemented or enabled.** This document proposes the production A1 interface that the [shared contract closure](shared-contract-closure.md) asks the team to confirm ("Confirm the proposed A1 output boundary and joint replay criteria"). It adds no code. Installation stays disabled. It does not change any template version, frozen AT01 fixture, B0 behaviour, A2 schema or the independent oracle. Every name introduced below is a proposal until Abhishikth, Arnold and Antony record approve or amend against the decision register in §12. As of r2, no owner has recorded a decision on any row (§12.1).

Owner: Alen (TIDE §8.1 and master assignment). Base: `phase-2-integration` at `6fbac888da671e3535b29e716212ff568d08255a`. Revision r1 is preserved unchanged as a separate file (SHA-256 `82170d8ae8d96b2c7fe391ed542871a135916716b32c96eb9ad1e35520e363c1`).

**Evidence read for r2** (read-only, 15 December 2026). Topic-branch code is evidence, not contract: r2 cites it to keep this proposal accurate, and only an owner decision recorded in §12 changes a contract.

| Input | Revision | Status |
|---|---|---|
| Arnold, `phase-2-arnold`: `phase2-closure-arnold.md`, migrations 0006 and 0007, `maintenance.py` | `d04d7e877dc3354a6d8da2bc3d94cd3ac21c90dc` | Topic branch. The document states: "Nothing in this document has been approved by the team." |
| Antony, `antony-phase-2`: `antony-guarded-a3-readiness.md`, `guarded.py`, `certified_acl.py` | `cc75c5ceefce29170761b698ed3e03836128a3e5` | Topic branch. The report "claims no additional sign-off". It also carries Arnold's 0006 and 0007 and a separate `0006_release_binding.sql` |
| Abhishikth, `abhishikth-phase-2` | `bedaa516ccafba82da81fdf4261acfa72d186566` | Unchanged since 12 December. No response to A1-M0 |
| `phase-2-integration` | `6fbac888da671e3535b29e716212ff568d08255a` | Contains neither migration 0006 nor 0007 |
| Alen's independent rerun of Arnold's 6,400-state differential | Pinned SHAs in §9.8 | Reproduction evidence, not a team decision |

**Revision r2.** Changes from r1. A full changelog is in the review package (`08-changelog-r1-to-r2.md`).
1. **Shared C-14 key.** A field-by-field comparison of `a1-key-v0` and Antony's `a3-fixed-1`, a convergence proposal that selects neither, and a new decision K-1 (§5.4).
2. **Authority lineage.** Migration 0007 provides one on topic branches. N-1 is updated, and a per-ledger versus per-tenant question is added (§3.3, §15.2).
3. **C-09 evidence.** The reproduced differential and the cross-project P-14 counterclaim (§9.8). The M6 row and the guard rules cite it (§9.4, §9.7).
4. **Coverage.** The migration 0006 interface. R-5 and R-8 are updated, and NOW and LATEST stay refused (§3.2, §9.5, §9.7, §15.1).
5. **Source dependencies.** A new decision, S-1 (§9.3, §15.3).
6. **Evidence identity.** R-2 was re-verified as still open on both topic branches (§5.3, §15.3).
7. **Joint replay.** Antony's acceptance gates are merged into J-1 and A1-M7 (§12.3, §14).
8. **Windows checkout.** The frozen-fixture hash checks assume an LF checkout; nothing is changed (§14).

Also: the register now separates owner-approved decisions, proposed amendments, unresolved decisions and implementation blockers (§12). A-5 adds Antony as an approving owner, because A3's diagnostics read the payload (§6.1). R-1 maps the fields A2 already stores (§6.2). The A1-M1 gate adds K-1 (§13). The A2 interfaces and questions are collected in §15.

**Revision r1** (kept for reference). Changes from r0:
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
| Arnold's A2 closure document at `d04d7e8` (topic branch, unapproved) | Migrations 0006 and 0007, `EvidenceDraft.coverage` and `expires_at`, the three A1 incompatibilities in its §4, and its C-09 and P-14 positions |
| Antony's readiness report and `guarded.py` at `cc75c5c` (topic branch, unapproved) | The `a3-fixed-1` key, `assess_candidate`, the temporal proposal and the A1 acceptance gates |
| Alen's independent rerun of the 6,400-state differential | The E1 to E3 results and the four E3 misses (§9.8) |

Where the closure and C-14 differ (key fields), r1 followed the closure and recorded the difference as decision A-2. r2 adds Antony's `a3-fixed-1` key as a second candidate and asks for one shared decision, K-1 (§5.4).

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

Validation: `snapshot.tenant == fence.tenant`, a well-formed `snapshot.snapshot_id` that equals `native_b0_result.snapshot_id`, `snapshot.point == native_b0_result.point` and `snapshot.point.known_epoch <= snapshot.committed_epoch`. Ownership requires `snapshot.complete is True`. List and Count require `issue` in `covered_relations`. Resolvers require all four relations. A failure gives `uncertified_view` or `binding_mismatch`. The certificates A1 will require are listed in §9.7. At the base commit the view does not expose certificate identities per partition (decisions R-5 and R-8), so these flags are the only certification evidence available. Arnold's migration 0006 (topic branch, §15.1) adds valid-time intervals, source instance, scope, generation and watermark to certificates. The view still does not hand A1 a `coverage_ref` naming the certificates it relied on.

### 3.3 `PolicyPin` (proposed protocol, owned by Antony)

| Member | Type | Today |
|---|---|---|
| `context` | `AuthorizationContext` (principal and policy epoch) | `PinnedRead.context` exists |
| `authority_lineage` | non-empty opaque string identifying the policy publisher's history | **Missing at the base commit.** The closure notes that "the production resolver has no such durable policy identity" (decision N-1). On topic branches, migration 0007 adds `policy_authority.policy_lineage_id` (Arnold, `d04d7e8`), and Antony's `CertifiedPin.lineage` carries it (`cc75c5c`). It is not on the integration branch and not approved (§15.2) |
| `resource_universe` | `None` (principal-wide) or `frozenset[str]` of trusted resource IDs the evaluation was restricted to | `PinnedRead.exact(..., scope=)` takes a scope, but the pin does not carry it (decision N-2). Antony's `CertifiedPin.scopes` is a different concept: a sorted tuple of `(source, scope)` ACL certificate keys (§5.4, K-1) |
| `authorize(context, resources, facts)` | returns `bool`; raises `ReadUnavailable` when authority is not current | `PinnedRead.authorize` exists |

Validation:

* `policy_pin.context == native_b0_result.authorization`, and `context.policy_epoch == fence.policy_epoch`. A mismatch gives `authority_mismatch`.
* `context.principal.tenant == fence.tenant`, which also gives `authority_mismatch` when it fails.
* A missing or empty lineage gives `authority_mismatch`. Until N-1 is decided and a lineage-bearing pin reaches the integration branch, every production compile therefore refuses. That is intended while installation is disabled. Tests use a controlled pin double only.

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

`a1-key-v0` is Alen's r1 candidate. r2 does not select it over Antony's `a3-fixed-1`: §5.4 compares the two and asks for one shared decision (K-1).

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
* **r2 note on A-3.** Team documents and code now contain three readings:
  1. this section: ASCII escapes, with every surrogate code point refused;
  2. the authorization handoff: "Canonical UTF-8 JSON uses sorted object keys, compact separators, ASCII escapes";
  3. literal UTF-8 through `store_codec.canonical` (`ensure_ascii=False`), which Antony's `a3-fixed-1` uses.

  Readings 1 and 2 produce the same bytes. A-3, under K-1, decides between them and reading 3 (§5.4).

### 5.3 Key digest and equality

`key_digest = sha256(canonical_key)` is an index value only. Equality always compares the full key (C-14). The existing `evidence_id` keeps 128 bits of SHA-256 over tenant and key. `Maintenance.install` deletes by `evidence_id` without comparing `canonical_key`, which conflicts with C-14 (decision R-2).

Re-checked for r2 at `d04d7e8` and `cc75c5c`: `install` still deletes from `witnesses`, `record_dependencies`, `predicate_guards`, `coverage_dependencies` and `evidence` by `evidence_id`, and compares no `canonical_key` first. This is Arnold's incompatibility #3 (§15.3).

### 5.4 Shared C-14 key: `a1-key-v0` and `a3-fixed-1` (new in r2, decision K-1)

**Why there must be one key.**
* A1 writes `EvidenceDraft.canonical_key`. A2 stores evidence under that string, and `Maintenance.lookup` finds it by exact equality.
* A3 computes its own key in `guarded.identity` and passes it to `assess_candidate`, which calls `Maintenance.lookup` with it.
* If the two strings differ by one byte for the same request, A3 never finds A1's evidence, and every request falls back to fresh evaluation.
* The shared key must also contain every input that can change the answer or its authorization. Leaving one out lets evidence be reused for a request it does not answer.

**What is compared.**
* `a1-key-v0`: §5.1 of this proposal, unchanged from r1.
* `a3-fixed-1`: `guarded.identity(pin, query, point, mapping, lease)` at `cc75c5c`, which A3 calls when it binds the native proof, together with the C-14 paragraph of Antony's readiness report.

Both are proposals. Neither is an approved contract, and this section selects neither.

| Aspect | `a1-key-v0` (Alen, r1) | `a3-fixed-1` (Antony, `cc75c5c`) | Same information? | Open point |
|---|---|---|---|---|
| Schema tag | `key_schema: "a1-key-v0"` | `schema: "a3-fixed-1"` | Yes. Different names | One tag for the shared key (A-10) |
| Tenant | `tenant`, from `fence.tenant` | Inside `principal` (`Principal.tenant`) | Yes | Shape only |
| Principal | `principal_id` | `principal`: `asdict(Principal)`, which is `{tenant, principal_id}` | Yes | Shape only |
| Restriction of the evaluation | `resource_universe`: `null` or sorted resource IDs | `scopes`: sorted `(source, scope)` ACL certificate keys. Must be non-empty and equal the certificates that cover the query domain | **No.** Different concepts | Which inputs actually restrict B0's evaluation (N-2) |
| Template, version, parameters | `template`, `template_version` and `params` as top-level fields | `query`: `query.to_payload()`, which is `{template, template_version, params}` | Yes | Nesting only |
| Valid-time selector | `{"mode": "fixed", "valid_at": "YYYY-MM-DDTHH:MM:SS.ffffffZ"}`. `{"mode": "now"}` is refused | `valid`: integer UTC microseconds, or the string `"NOW"` | Yes, for fixed | Representation (A-4). Typed mode object or integer-or-string |
| Transaction-time selector | `{"mode": "fixed", "known_epoch": n}`. `{"mode": "latest"}` is refused | `tx`: integer epoch, or the string `"LATEST"` | Yes, for fixed | Representation |
| Mapping | `{scope, revision, digest}` for List and Count, otherwise `null` | `asdict(MappingIdentity)`, which is `{revision, digest}`, or `null` | **Partly.** A3 leaves out the mapping scope | Is the scope determined by the query, or must it be in the key? |
| Data lineage | `data_lineage`: `fence.lineage_id` | `data`: `pin.fence.lineage_id` | Yes | — |
| Policy authority lineage | `authority_lineage`, from the pin (N-1) | `authority`: `pin.lineage`, the migration 0007 policy lineage | Yes, once N-1 is settled | N-1 (§15.2) |
| ACL publisher and upstream lineage | Absent | `publisher`: `pin.acl.publisher`. `lineage`: `pin.acl.lineage` | **No.** A3 has two more fields | Does every publisher or upstream change rotate the policy lineage? |
| Policy epoch, coverage and mapping generations, snapshot | Excluded. Checked at use (bundle identity, §6.2) | Excluded. Antony: "Validate ... separately" | Yes | — |
| Equality | Full key. The digest is only an index (§5.3) | "Compare the complete canonical string, never a truncated index hash" | Yes | R-2 is still needed on the A2 side |
| Encoding | ASCII-escaped JSON, sorted keys, compact separators, `allow_nan=False`. Every surrogate code point refused (§5.2) | `store_codec.canonical`: sorted keys, compact separators, `ensure_ascii=False` (literal UTF-8). No surrogate check. `allow_nan` left at its default | **No** | A-3 |
| Temporal modes | Fixed only, in this revision | Fixed, NOW and LATEST, each with a lease | A1 is narrower | A1 keeps NOW and LATEST refused (R-8, §9.5) |

**Analysis.**
1. **Most differences are representation, not information.** Tenant and principal, the template payload, the data lineage and the excluded generations carry the same content in both designs. They need one agreed shape, not a semantic decision.
2. **Three differences are semantic** and should be decided on their merits:
   * **Evaluation restriction (N-2).** If A3's certificate `scopes` restrict which facts B0 may use, they belong in the key. If A1's `resource_universe` (from `PinnedRead.exact(..., scope=)`) also restricts it, it belongs there too. Both can be present. One can stand in for the other only if the owners show the two are equivalent.
   * **Mapping scope.** If one mapping revision and digest can apply to two scopes, the scope must be in the key. If the query parameters determine the scope uniquely, it is redundant but harmless.
   * **ACL publisher and upstream lineage.** If every change of publisher or upstream lineage rotates the policy lineage, these fields are redundant. If some change does not, leaving them out could let evidence compiled under one ACL history be reused under another.
3. **Encoding (A-3).**
   * ASCII escaping makes two distinct strings collide when one holds a pair of surrogate code points, unless surrogates are refused (§5.2).
   * Literal UTF-8 does not collide, but `str.encode("utf-8")` raises on any surrogate code point, so such a key cannot be hashed or stored as UTF-8.
   * Either way, surrogate code points must be refused before encoding. If `validate_identifier` refused them (the separate question under A-3), both encodings would be collision-free, and the remaining choice would be only the byte representation.
4. **Instants (A-4).** A2 stores microseconds as integers (`store_codec.to_us`), and `a3-fixed-1` uses them in the key. r1's string form is easier to read and sorts correctly as text. Both represent UTC microseconds without loss.
5. **Selector typing.** A field that holds an integer or a string (`valid`: integer or `"NOW"`) stays unambiguous only while no string instant is ever allowed in it. A mode object names the mode explicitly. Both can be decoded today.

**Convergence proposal.** This is offered for owner decision and selects neither design.
* **C1.** One key function in one shared module that imports neither A3 internals nor the oracle. A1 calls it to fill `EvidenceDraft.canonical_key`. A3 calls it to look up evidence and to bind proofs. Where it lives is part of K-1.
* **C2.** The field set is everything both designs already agree on: tenant, principal, template, version, parameters, both selectors, mapping revision and digest, data lineage and policy authority lineage. To it are added the outcomes of the three semantic questions in point 2.
* **C3.** The exclusions stay as both designs have them. Policy epoch, coverage and mapping generations and the snapshot are checked when the evidence is used.
* **C4.** Surrogate code points are refused at the boundary, in `validate_identifier` or in the key function, whichever encoding is chosen.
* **C5.** The representation (encoding, instant form, selector typing, nesting and schema tag) is settled once, by Abhishikth with Antony, and recorded as A-3, A-4 and A-10. Alen's r1 choices are one option; the `a3-fixed-1` choices are the other.
* **C6.** Equality always compares the full key. A2 compares `canonical_key` before it deletes or replaces evidence (R-2).
* **C7.** The shared key ships with fixed test vectors covering the A1-M1 list in §14. Both A1 and A3 tests run them, so the two sides cannot drift apart.

**Decisions required (K-1).**

| ID | Question | Owners |
|---|---|---|
| K-1a | Where the shared key function lives, and who maintains it | All four |
| K-1b | Which evaluation restriction goes in the key: certificate scopes, resource universe, or both (N-2) | Antony, with Abhishikth |
| K-1c | Whether the mapping scope goes in the key | Abhishikth, Antony |
| K-1d | Whether the ACL publisher and upstream lineage go in the key, or proof that the policy lineage subsumes them | Antony, Arnold |
| K-1e | Encoding and surrogate handling (A-3) | Abhishikth |
| K-1f | Instant and selector representation (A-4) | Abhishikth, Antony |
| K-1g | Schema tag and version strings (A-10) | Abhishikth |
| K-1h | Ratification of the complete key | All four |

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

**r2 note on A-5.** Antony's `guarded.assess_candidate` (`cc75c5c`) looks up A2 evidence by key and expects `result["native"]`, the canonical `asdict` of the native B0 result. It is private diagnostics only and never returns a hit. The payload above has no `native` member. Either the payload also carries that projection, or A3 reads this payload. A-5 therefore adds Antony as an approving owner.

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

**r2 note on R-1.** On Arnold's topic branch the `evidence` table gains `lineage_id` and `expires_at`, and `EvidenceDraft` gains `coverage` (a tuple of `(relation, partition)` pairs) and `expires_at`. Three fields of this record would map onto them:
* `expiry` to `expires_at`;
* `dependencies.coverage` to `coverage`, once R-5 settles the partition identity;
* `bundle_identity.generation_vector.lineage_id` to `lineage_id`.

Nothing stores the rest of the record, its digest or the compiler revision. That part still needs R-1.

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
| `sources` | Union of every `SourceReference` (`source_id`, `version`, `resource_id`), including additional sources. A2 has no source index yet, and `EvidenceDraft` has no field for these (decision S-1, §15.3) |
| `acl_resources` | Union of `required_resources` over all atoms |
| `coverage` | Every certificate required by §9.7 for the template, each bound to `coverage_generation` and, once R-5 and R-8 are delivered, to its certificate identity, transaction-time watermark and valid-time interval. On Arnold's topic branch, A2 accepts `(relation, partition)` pairs and indexes them in `coverage_dependencies` with no source instance or certificate identity (R-5, §15.1) |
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
* The reproduced differential (§9.8) gives a concrete case. Under interpretation B, a write changes the answer, the three targeted membership guards do not match it, and only `issue.*` does.

### 9.5 Temporal expiry (C-12)

* Fixed `valid_at` and fixed `known_epoch`: `{"mode": "fixed", "next_boundary": null}`. There is no elapsed-time expiry, but policy, coverage, mapping and dirty-state checks still apply when the evidence is used.
* `now` and `latest`: refused (`unsupported_temporal_mode`). A sound bound needs the earliest relevant start or end over every candidate, including currently absent and denied ones. A1 has no trusted candidate read for that. Valid-time certificates exist only on Arnold's topic branch, unapproved (R-8), and no trusted next-change bound exists. Antony's temporal proposal (`cc75c5c`) requires such a bound for NOW, and for LATEST additionally the same committed head at evaluation, seal and claim. The closure says: "Refuse latest reuse without a proven boundary."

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
| M6 | Effective issue rows in another project Q | **Not returned** by the reader | — | None under interpretation A. Under interpretation B the reader would have to return them, and their partitions would need certificates. This depends on P-14 and is not decided here. §9.8 shows that, under B, a write in this category changes the answer for P while no targeted guard matches it |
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

**r2 status of these findings.** This is from Arnold's topic branch, unapproved:
* Migration 0006 adds `source_instance` and `scope_id` columns to `coverage`. But the lookup index stays `(tenant, relation, partition_key)`, and `coverage_dependencies` is keyed by `(tenant, relation, partition_key, evidence_id)`. Finding 1 therefore still holds for coverage dependencies.
* The move frontier certifies a connector-owned partition only if every partition of the same relation and source instance registered by `known_epoch` is certified. That addresses missed moves conservatively.
* Whether the frontier also covers finding 2 for partitions that no scope registers, such as `<unscoped>`, is question Q-C4 for Arnold (§15.1).

**What A1 does.** Once R-5 is delivered:
* the view exposes `coverage_ref`, the exact certificates it relied on;
* A1 records them as coverage dependencies;
* A1 refuses `uncertified_view` if any required certificate is missing.

Until then, with installation disabled, A1 checks only the flags described in §3.2. This is a known gap, recorded here rather than hidden. Once the requirement is enforced, List and Count over the current fixtures will be refused until the M3–M5 certificates exist. That is the intended conservative outcome. A1 v0 refuses NOW and LATEST (§9.5).

### 9.8 Reproduced differential and C-09 implications (new in r2)

**What was run.** Alen independently reran Arnold's 6,400-state differential (`tide-research/docs/experiment-6400-differential.md` on `phase-2-arnold`):
* 20 seeds × 80 steps × 4 membership keys: List and Count for `jira:demo:project:100` and `jira:demo:project:200`;
* fresh clones checked out with `core.autocrlf=false`, CPython 3.13.11 (Arnold used 3.13.1).

Pinned revisions:
* original harness and TIDE code: `fc3e2c479838a82b02a99bac5eb0e23d7768c7eb`;
* D3 oracle: `0fb7b3639266b5b2404ed688f25456f6df7521b7`;
* D4.3 oracle: `74378ffb45f91ba9e4a52a88b96526e906f4d46f`;
* closure code: `b45f853433a8a9a397429263172756203fe5f075`. Its `tide/`, `tide-oracle/` and harness are identical to `64a7fcf` and `241cc71`, and its tide-oracle tree is identical to `74378ff`.

| Run | Code | Oracle | E1 agree (exact / insufficient) | P-14 splits | Other disagreements |
|---|---|---|---|---|---|
| D3 | `fc3e2c4` | `0fb7b36` | 6,260 (2,214 / 4,046) | 140 | 0 |
| D4.3, original code | `fc3e2c4` | `74378ff` | 6,260 (2,214 / 4,046) | 140 | 0 |
| D4.3, closure code | `b45f853` | `b45f853` (same tree as `74378ff`) | 6,312 (1,186 / 5,126) | 88 | 0 |

| Reuse check | Checks | Misses |
|---|---|---|
| E2 (A2 with B0), full guards | 644 | 0 |
| E2 (A2 with B0), targeted guards | 1,502 | 0 |
| E3 (A2 with the oracle), targeted guards | 1,502 | **4** |
| E3 (A2 with the oracle), full guards | 644 | 0 |
| E3 (A2 with the oracle), witness-scoped guards | 1,246 | 0 |

The E2 and E3 numbers are the same in all three runs. Every split is B0 `exact` against oracle `insufficient_data`. The output files are byte-identical, with only the `config` member removed:
* the D3 output equals Arnold's committed original results;
* the D4.3 original-code output equals the D3 output;
* the closure output equals Arnold's committed closure results.

**The four E3 misses.** They are seed 2 step 65 and seed 8 step 16, each for `list:` and `count:jira:demo:project:200`. Arnold's classifier labels all four: cached `exact`, oracle fresh `insufficient_data`, B0 fresh equal to the cached answer, P-14 counterclaim.

Alen's own probe replayed each seed to the miss step and compared the ledger rows before and after that step. In every case:
* The step adds a new **effective** issue row in **project 100** for an issue that the cached project-200 answer already contains:
  * seed 2: `issue-1-alt@10065`, for `jira:demo:issue:1`;
  * seed 8: `issue-5-alt@10016`, for `jira:demo:issue:5`.
* The original project-200 rows (`issue-1@10063` and `issue-5@10007`) stay open, so the issue has effective rows in two projects. This is the cross-project P-14 counterclaim.
* **None of the three targeted guards match the new row.** It is not in project 200, it is not `<unscoped>`, and its basis is not observed. **Only `issue.*` matches it.**

The two interpretations then diverge:
* Under interpretation A, B0's answer for project 200 does not change, which is consistent with E2's 0 misses.
* Under interpretation B, the answer becomes `insufficient_data`, and nothing in the targeted set invalidates the cached `exact`.

**Implications for C-09 and A1-M4.**
* **Targeted guards.** They were complete for interpretation A on this workload. That is not a proof of completeness in general.
* **Under interpretation B,** the answer for P also depends on effective rows for the same issues in other projects (category M6, §9.7). The targeted set records no such dependency.
* **Witness-scoped guards** had 0 misses in 1,246 synthetic checks. That is evidence, not a proof of completeness.
* **What A1 emits.** A1 emits all four membership guards, including `issue.*` (§9.4). J-2 stays as recommended.
* **Before any guard is narrowed:**
  * P-14 must be decided;
  * completeness must be shown for the chosen interpretation over every M category, by an independent check (Arnold's closure assigns the independent C-09 check to Alen);
  * all four owners must approve.
* **This does not resolve P-14.** It shows what each interpretation requires of the guards. The choice stays with all four owners, and both P-14 regression cases are kept.

**Limitations of this evidence.**
* **Shared coverage judgment.** The packet's `complete` flag comes from B0's reader. E1 cannot detect reader coverage errors, and the closure's shift between exact and insufficient moves both evaluators together.
* **Not fully independent.** The harness imports the oracle in process, and the guard sets come from the oracle's generator. The probe reuses the harness's `OracleWorld` and `step()` to replay states, and uses `tide.dependencies.match` to test guard matches. The row comparison and conclusions are Alen's.
* **Narrow workload.** List and Count only, two projects, one source instance, synthetic seeded data, one process. Ownership and resolvers are not exercised.
* **Scope of the result.** The runs are deterministic. They confirm that the code produces the reported numbers, not that the workload covers real change patterns.
* **Provenance.** The `config` of Arnold's committed original results records no oracle commit. Pinning `0fb7b36` reproduced it byte for byte, which supports the attribution but does not prove it.

## 10. Independence from the TIDE oracle

* Production A1 imports only the standard library and shared `tide.*` types. It never imports `tide_oracle`, `tide-oracle/tests`, `at01_harness` or any oracle builder. A static test in `tide-research` will assert this in A1-M2.
* The oracle stays unchanged and keeps its own independence suite. Neither side's output feeds the other at runtime.
* Comparison happens only in tests, at the edges, through a `python -I` subprocess on neutral packets, as `test_policy_replay_v2.py` already does.
* Arnold's `test_a1_reference_compat.py` (`d04d7e8`) runs the oracle's D3 reference compiler in a `python -I` subprocess and maps its output onto `EvidenceDraft`, as a check of shape and storage. That is not production evidence, and production A1 does not reuse that compiler.
* The same person owns both the oracle and A1, so correlated errors are a risk. Mitigations:
  * write A1 from this document and the B0 types, never from oracle code;
  * get review from another owner;
  * use differential and mutation testing against hand-labelled cases.

## 11. Installation: disabled

`CompiledEvidence.installable` is always `False`, and A1 never calls `Maintenance.install`. Enabling installation needs all of the following, recorded as a separate decision:

* R-1 (metadata storage), R-2 (key equality on install) and R-6 (fence covers key schema and compiler revision);
* N-1 (lineage-bearing pin);
* K-1, which decides A-2, A-3, A-4, A-10 and N-2 together (key and codec, §5.4);
* S-1 (source dependencies indexed by A2) and R-5 (coverage dependencies with source instance and certificate identity);
* a passing joint replay (J-1) on every template.

## 12. Decision register

This section has four parts, kept separate: owner-approved decisions (§12.1), proposed amendments (§12.2), unresolved decisions (§12.3) and implementation blockers (§12.4).

### 12.1 Owner-approved decisions

**None.** No owner has recorded approve, approve with conditions or amend on any of the 30 rows in §12.3.
* No reply exists in any published branch or in the review materials.
* A1-M0 had not been published when Antony's report was written: "Alen's production A1 package and document pilot were absent from the published refs inspected."

| Status | Meaning | Rows as of r2 |
|---|---|---|
| APPROVED | Every named owner recorded approve | 0 |
| APPROVED WITH CONDITIONS | Every named owner approved, and the conditions are recorded | 0 |
| AMENDMENT REQUIRED | An owner recorded amend, with one distinguishing case | 0 |
| UNRESOLVED | No recorded decision | 30 |

An owner reply moves a row out of UNRESOLVED. A changed recommendation does not. In the readiness review before r2, some rows were flagged as needing amendment because new evidence had made r1 out of date. r2 makes those amendments (§12.2). Their owner status stays UNRESOLVED.

Related decisions exist, but they are not A1 rows and do not change this register:
* Antony approved rows 5 and 6 of Arnold's C-17 release table and amended rows 1–4, 7 and 8 (Arnold's closure §10, `d04d7e8`).
* The M1.5 approval register records research approval for the standalone four-template semantics with synthetic mappings.

Some positions are on record without being approvals:
* Arnold (`d04d7e8` §3 and §13) and Antony (`cc75c5c`) both keep all four provisional C-09 guards. Antony's gate table says "No three-guard optimization".
* Abhishikth's position on J-2 and P-14 is not on record.

### 12.2 Proposed amendments in r2

These are changes to Alen's recommendations or their context, made because of new evidence. They are proposals, not decisions.

| # | Rows | Amendment | Where | Evidence |
|---|---|---|---|---|
| 1 | K-1 (new), A-2, A-3, A-4, A-10, N-2 | One C-14 key and codec shared by A1 and A3: comparison and convergence proposal | §5.1–§5.4 | `a3-fixed-1` in `guarded.identity` (`cc75c5c`) |
| 2 | N-1 | A lineage now exists on topic branches; per-ledger versus per-tenant question | §3.3, §15.2 | Migration 0007 (`d04d7e8`); `CertifiedPin.lineage` (`cc75c5c`) |
| 3 | J-2, A-9, R-5 (M6) | Reproduced differential, the cross-project counterclaim, and conditions for narrowing guards | §9.4, §9.7, §9.8 | Alen's reproduction |
| 4 | R-5, R-8 | Coverage interface from migration 0006; VT certificates exist on a topic branch; NOW and LATEST stay refused | §3.2, §9.5, §9.7, §15.1 | Migration 0006 (`d04d7e8`) |
| 5 | S-1 (new) | Source dependency representation | §9.3, §15.3 | Arnold's incompatibility #2 |
| 6 | R-2 | Re-verified as still open | §5.3, §15.3 | `install` at `d04d7e8` and `cc75c5c` |
| 7 | J-1 | Antony's acceptance gates merged | §12.3, §14 | Antony's gate table (`cc75c5c`) |
| 8 | Test baseline | Frozen-fixture hash checks assume an LF checkout | §14 | Arnold's closure §12; Alen's runs |
| — | A-5, R-1 | A3's payload expectation; fields A2 already stores | §6.1, §6.2 | `assess_candidate` (`cc75c5c`); migration 0006 |

### 12.3 Unresolved decisions

* **Recommendation** is Alen's. Alen has endorsed it for submission, but it is **not** a team decision or an approved contract.
* **Status** uses the labels in §12.1. To decide a row, each named owner replies **approve** or **amend**; an amendment gives one distinguishing case.
* **r2** marks rows whose recommendation or evidence changed in this revision.
* **Gates** names the milestone that cannot start until the row is decided (§12.4, §13).

| ID | Approving owners | Question | Recommendation (Alen, not approved) | Status | r2 | Gates |
|---|---|---|---|---|---|---|
| A-1 | All four | Does the closure boundary supersede the TIDE §8.1 pseudocode, so that A1 neither reads, transacts nor installs? | Yes (§2) | UNRESOLVED | — | A1-M1 |
| A-2 | Abhishikth, Antony (decided under K-1) | Key fields: C-14, the closure set or `a3-fixed-1`? | r1 recommended the closure set (§5.1). r2 asks for one shared field set under K-1, following §5.4 C2 | UNRESOLVED | Amended | A1-M1 |
| A-3 | Abhishikth (decided under K-1) | Canonical encoding and invalid strings | r1 recommendation unchanged (§5.2). r2 lists three readings and shows that surrogate refusal is needed under either encoding (§5.4) | UNRESOLVED | Amended | A1-M1 |
| A-4 | Abhishikth (decided under K-1) | Instant format | r1: a six-digit microsecond string with a `Z` suffix. Integer UTC microseconds, as A2 and `a3-fixed-1` use, is an equal option (§5.4) | UNRESOLVED | Amended | A1-M1 |
| A-5 | Abhishikth, Antony | Payload shape | §6.1. Count uses `rows` plus `visible_count`. Reconcile with A3's `result["native"]` | UNRESOLVED | Amended (owner added) | A1-M3 |
| A-6 | Abhishikth | Ordering | Rows by `row_id` code point; proofs by canonical encoding | UNRESOLVED | — | A1-M3 |
| A-7 | Abhishikth | Atom role names | Relation names, in B0 resolver order | UNRESOLVED | — | A1-M3 |
| A-8 | Abhishikth, Antony | Refusal categories and their status | §8. All internal. P-17 public ordering unaffected | UNRESOLVED | — | A1-M2 |
| A-9 | All four (P-14 owners) | Should A1 assert that membership atoms are effective assertions in P? | Yes, as a structural check. It **does not resolve P-14** (§9.1), and it does not bear on guard completeness (§9.8) | UNRESOLVED | Evidence added | A1-M3 |
| A-10 | Abhishikth (decided under K-1) | Compiler revision and schema version strings | r1 strings (§6.2). The shared key's schema tag is chosen under K-1g | UNRESOLVED | Amended | A1-M1 |
| A-11 | Abhishikth, Arnold | Memory bound | Proxy limits in process; peak memory measured in the benchmark | UNRESOLVED | — | A1-M5 |
| R-1 | Arnold, Abhishikth | Where `EvidenceMetadata` is stored | One metadata column plus its digest, verified on read. Reuse also checks lineage, compiler revision and expiry. §6.2 maps the fields A2 already stores | UNRESOLVED | Amended | Installation |
| R-2 | Arnold | `install` and `evict` delete by a truncated `evidence_id` without comparing keys | Compare the stored `canonical_key` inside the writer transaction. A mismatch writes nothing (C-14). Still open at `d04d7e8` and `cc75c5c` | UNRESOLVED | Re-verified | Installation |
| R-3 | Arnold | Meaning of `(row_id, witness_id)` in witness slots | §4.1 | UNRESOLVED | — | A1-M3 |
| R-4 | Arnold | `compile_epoch` | `fence.data_epoch`, as A2 tests use, rather than the view head | UNRESOLVED | — | A1-M3 |
| R-5 | Arnold, Abhishikth | Coverage certificates for the reader's universe | §9.7, plus Q-C1 to Q-C5 in §15.1: source instance in coverage dependencies, certificate identity in `coverage_ref`, and the frontier for unregistered partitions | UNRESOLVED | Amended | A1-M4, Installation |
| R-6 | Arnold | Fence scope | Add the key schema and compiler revision to the install fence (C-16) | UNRESOLVED | — | Installation |
| R-7 | Arnold | Byte accounting | Measure actual retained bytes, including indexes, instead of the 64-byte posting estimate | UNRESOLVED | — | A4 work |
| R-8 | Arnold | Valid-time certification | Certificates carry a valid-time interval covering `t` for effective categories (§9.7); implemented on Arnold's topic branch but not approved. NOW and LATEST stay refused until a trusted next-change bound also exists | UNRESOLVED | Amended | A1-M6 (NOW/LATEST) |
| R-9 | Arnold | Wildcard vocabulary | `key_kind` `*` with `key_value` `*` for relation wildcards, as in `test_closure_controls.py` | UNRESOLVED | — | A1-M4 |
| N-1 | Antony, Arnold | Durable authority lineage on the pin | A lineage stored with the policy epoch in one writer transaction, rotated on restore and on any non-continuous publication. Migration 0007 and `CertifiedPin.lineage` provide one on topic branches; its scope, who mints it, and its rotation triggers need confirming (Q-L1 to Q-L3) | UNRESOLVED | Amended | A1-M1 (key field) |
| N-2 | Antony (decided under K-1) | Definition of `resource_universe` | The trusted task scope passed to the pinned evaluation, or `null` when principal-wide. Reconcile with A3's certificate `scopes` (K-1b) | UNRESOLVED | Amended | A1-M1 (key field) |
| N-3 | Antony, Abhishikth | Home of `required_resources` | Shared model types, so that A1 does not import A3 internals | UNRESOLVED | — | A1-M3 |
| N-4 | Antony | Is A1's recheck a consistency check only? | Yes. Release authorization stays at the A3 seal | UNRESOLVED | — | A1-M3 |
| N-5 | Antony | Public handling of refusals | Fresh certified fallback or a generic withheld response; never expose the refusal detail | UNRESOLVED | — | Installation |
| J-1 | All four | Joint replay criteria | The closure sequence, judged independently at the actual sealed point, including Antony's gates on all four templates: install, hit, revoke, alternate witness, new grant, absent partner, insertion, expiry, overflow and rejudge at seal. Hits, fresh fallbacks, withholds, failed installs and mismatches are recorded separately | UNRESOLVED | Amended | A1-M7 |
| J-2 | All four | Membership guards | Keep all four provisional guards, including `issue.*`, until P-14 is decided and targeted-guard completeness is shown for the chosen interpretation (§9.8). The three-key alternative stays experimental | UNRESOLVED (all four guards kept meanwhile) | Evidence added | — |
| J-3 | All four | Enabling installation | Only after the §11 conditions are met | UNRESOLVED (installation disabled meanwhile) | — | Installation |
| S-1 | Arnold, Antony | Source dependency representation (C-13) | A1 emits `dependencies.sources` as the sorted union of `(source_id, version, resource_id)`, additional sources included (§9.3). A2 decides how it indexes and invalidates them (Q-S1 to Q-S4, §15.3) | UNRESOLVED | New | A1-M4, Installation |
| K-1 | All four | One C-14 key and codec shared by A1 and A3 | §5.4 convergence proposal C1–C7. Decides A-2, A-3, A-4, A-10 and N-2 together, through K-1a to K-1h | UNRESOLVED | New | A1-M1 |

### 12.4 Implementation blockers

**A1-M1 (canonical key, codec and digest) is blocked by:**
1. **Publication for review.** Neither r1 nor r2 is on any shared ref yet. Owners cannot decide on a document they have not seen.
2. **K-1**, with A-2, A-3, A-4, A-10 and N-2.
3. **A-1**, the A1 boundary.
4. **N-1**, the authority lineage key field.

There is also one integration prerequisite, which is not a decision. Migration 0007 is not on `phase-2-integration` at `6fbac88`. A1-M1 unit tests can use a controlled pin double, as §3.3 already allows, but integration tests need a lineage-bearing pin on the base branch.

**Later milestones:**

| Milestone | Blocking rows |
|---|---|
| A1-M2 admission and refusals | A-8 |
| A1-M3 proofs and authorization | A-5, A-6, A-7, A-9, R-3, R-4, N-3, N-4 |
| A1-M4 guards and dependencies | R-5, R-9, S-1 |
| A1-M5 limits | A-11 |
| A1-M6 expiry, NOW and LATEST | R-8, plus a trusted next-change bound (Antony's temporal proposal) |
| A1-M7 joint replay | J-1 |
| Installation (stays disabled) | J-3; R-1, R-2, R-5, R-6, S-1, N-1, N-5 and K-1 decided; J-1 passing on every template |
| Any narrowing of C-09 guards | P-14 decided; J-2; completeness shown for the chosen interpretation (§9.8) |

## 13. Milestone gate for A1-M1

A1-M1 (canonical key, codec and digest) does **not** start until the relevant owners have recorded a decision on every row below. The rows marked "under K-1" are decided together, so that A1 and A3 share one key.

| Row | What it fixes | Approving owners |
|---|---|---|
| K-1 | One key and codec shared by A1 and A3 (§5.4) | All four |
| A-1 | The A1 boundary | All four |
| A-2 | Key fields (under K-1) | Abhishikth, Antony |
| A-3 | Encoding and surrogate handling (under K-1) | Abhishikth |
| A-4 | Instant format (under K-1) | Abhishikth |
| A-10 | Schema and codec version names (under K-1) | Abhishikth |
| N-1 | Authority lineage, a key field | Antony, Arnold |
| N-2 | `resource_universe` or certificate scopes, a key field (under K-1) | Antony |

If an owner amends a row, this proposal is revised first, and A1-M1 follows the amended text. Later milestones are gated by the rows marked against them (§12.4). Installation remains disabled until J-3 is decided, and all four provisional C-09 guards remain in force throughout.

## 14. Planned acceptance tests (later milestones, not run here)

| Milestone | Tests |
|---|---|
| A1-M1 key and codec | ASCII escaping vectors (non-ASCII, characters above U+FFFF, control characters); refusal of lone and paired surrogate code points, including `"\ud83d\ude00"` versus `"\U0001F600"`; `"café"` versus `"cafe" + U+0301` stay distinct; two templates sharing version 1; identical IDs across tenants; equivalent parameter serialization; fixed versus dynamic selectors; mapping revision and digest; lineage change; digest collision handled by full-key equality; byte stability |
| A1-M2 admission and refusals | One test per refusal category; stage precedence; no exception escapes; static check against oracle imports |
| A1-M3 proofs and authorization | Every alternative kept; duplicate proof refused; count equals rows; empty results; unknown fact version; source mismatch; denied provenance on one atom; outage during the recheck; universe narrowing |
| A1-M4 guards and dependencies | Guard set per template, including empty results and missing join partners; union of records, sources and ACL resources across alternatives; mapping binding. The §9.8 cross-project counterclaim states (seed 2 step 65, seed 8 step 16) become new, separately versioned regression cases under both P-14 interpretations, checking that `issue.*` invalidates them |
| A1-M5 limits | Each bound at limit and at limit plus one; deadline; never a partial output |
| A1-M6 expiry | Fixed mode only; NOW and LATEST refused |
| A1-M7 joint replay | Antony's gates on all four templates: install, hit, revoke, alternate witness, new grant, absent partner, insertion, expiry, overflow and rejudge at seal. Also duplicate deliveries, proof withdrawal, empty joins and concurrent writes. Judged against independent D4 judgments at the actual sealed point, with the oracle run as a separate process (J-1) |

Regression rules:

* The 94 frozen AT01 checkpoints and their expectations stay byte-identical.
* Cases for amended contracts, such as P-14 under interpretations A and B, go in new, separately versioned fixtures. They never edit v1.
* The independent oracle and its isolation checks are not modified.
* **Line endings.** The hash checks on the frozen fixtures assume an LF checkout.
  * On Windows with `core.autocrlf=true`, the checkout has CRLF endings, and `test_frozen_at01_fixture_files_are_unmodified` fails. Arnold reports 3,240 passed and 1 failed on CRLF, and 3,241 passed on an LF export. Alen observed the same failing test.
  * Test baselines in this proposal and in the A1-M1 acceptance criteria are therefore stated for an LF checkout.
  * The fixtures and the hash test stay unchanged. Adding `-text` attributes for the affected fixture paths is a separate proposal for team review (review package file `04-windows-eol-proposal.md`). Nothing here changes `.gitattributes`.

## 15. A2 interfaces on topic branches, and open questions (new in r2)

**Status of this section.**
* Everything below is implemented on `phase-2-arnold` at `d04d7e8` and carried into `antony-phase-2` at `cc75c5c`.
* None of it is on `phase-2-integration` at `6fbac88`.
* Arnold's closure document records all of it as unapproved.

A1 cites these interfaces to ask precise questions, not as contracts. The three A1 incompatibilities listed in Arnold's closure §4 are covered by §15.1 (#1), §15.3 source dependencies (#2) and §15.3 evidence identity (#3).

### 15.1 Migration 0006: VT certificates and coverage dependencies

| Interface | What it provides | Relevance to A1 |
|---|---|---|
| `coverage.valid_from`, `coverage.valid_to` | A half-open valid-time interval per certificate, in UTC microseconds. NULL, on rows written before 0006, means unbounded | R-8; the VT requirement in §9.7 |
| `coverage.source_instance`, `scope_id`, `generation`, `watermark` | Certificate provenance | The R-5 binding list in §9.7 |
| `source_scopes.generation`, `valid_from`, `valid_to`; `scope_partitions.registered_epoch` | Reconciliation generation and window; registration epoch for the move frontier | Transaction-time reproducibility of certification |
| Move frontier | A connector-owned partition is certified only if every partition of the same relation and source instance registered by `known_epoch` is certified | The missed-move rule in §9.7 |
| `event_rejections`, `move_audit` | Durable rejections, and an audit of moves and withdrawals | Lifecycle completeness |
| `coverage_dependencies (tenant, relation, partition_key, evidence_id)` | Evidence is dirtied when coverage is lost | Target for A1's `dependencies.coverage` |
| `evidence.lineage_id`, `evidence.expires_at`; `EvidenceDraft.coverage`, `EvidenceDraft.expires_at` | Evidence bound to its lineage and expiry; coverage pairs supplied by A1 | R-1, §6.2, §9.5 |

Packet-v1 bundles carry `required_partitions: null` (oracle E-5). Arnold's reference compatibility test therefore fills `EvidenceDraft.coverage` from A2's own `certification(...)` frontier.

**Questions for Arnold**, from incompatibility #1, `coverage_ref.required_partitions` (R-5):
* **Q-C1 Partition identity.** Will `coverage_dependencies` and `EvidenceDraft.coverage` carry the source instance, so that the `<unscoped>` and `*` partitions of two connectors are distinct (§9.7, finding 1)? Information needed: the partition key format.
* **Q-C2 Certificate identity.** Will the certified view expose, for each required partition, the certificate identity, watermark and VT interval it relied on (`coverage_ref`)? Is `required_partitions` part of the bundle identity, or metadata checked at reuse?
* **Q-C3 Who computes the list.** Should A1 compute the required partitions from the template (§9.7) and A2 verify them, or should A2 supply its frontier and A1 record it?
* **Q-C4 Unregistered partitions.** Does the frontier cover `<unscoped>` and other-project partitions that no scope registers (M3 to M5)?
* **Q-C5 Interpretation B.** Under interpretation B, would other-project effective partitions (M6) need certificates? This waits for P-14.

### 15.2 Migration 0007: policy authority lineage

| Interface | What it provides | Relevance to A1 |
|---|---|---|
| `policy_authority (singleton, policy_lineage_id, rotated_epoch, reason)` | One policy lineage per ledger (`singleton = 1`), initialised as `policy:` followed by a random value | N-1 `authority_lineage` |
| Rotation | Restore rotates both lineages. `Maintenance.rotate_policy_lineage` rotates the policy lineage alone, advances every policy epoch, invalidates READY evidence (reason `policy_lineage`) and voids unclaimed releases | Evidence keyed on the old lineage can no longer be found after rotation |
| `releases.policy_lineage_id`, `scope`, `acl_certification`, `resolver_generation` (metadata, not identity), `claim_token`, `claimed_at_us`, `dispatch_policy_epoch`, `evidence_key` | The C-17 binding, and an optional link from a release to its A2 evidence | J-1 "rejudge at seal"; delayed dispatch |
| `CertifiedPin.lineage`, `.scopes`, `.acl.publisher`, `.acl.lineage` (Antony, `cc75c5c`) | The lineage and the ACL identity on the pin | §3.3, §5.4 |

**Questions for Antony and Arnold** (N-1, K-1d):
* **Q-L1 Scope.** Is there one lineage per ledger or one per tenant? A per-ledger lineage makes every tenant's evidence unreachable when one tenant's authority history breaks. That is safe, but broad.
* **Q-L2 Rotation triggers.** Who mints the lineage, and does a non-continuous publication rotate it: a gap, a stale replacement, a new publisher or a new upstream lineage? The answer decides K-1d.
* **Q-L3 Integration.** When do 0006 and 0007 reach the integration branch, and is the singleton design the intended contract?

### 15.3 Source dependencies and evidence identity

**Source dependencies (S-1, Arnold's incompatibility #2).** A2 indexes records, guards and coverage, but not sources.
* **Q-S1 Trigger.** Is evidence invalidated on a source version change, a resource change, or both?
* **Q-S2 Index.** Is there a separate source index, or are sources merged with record dependencies?
* **Q-S3 Images.** Are old and new images needed for sources, as they are for facts?
* **Q-S4 Absence.** How is a dependency on a missing source represented, or is that left to guards?

Information needed: A2's proposed index schema, and one worked example of a source update invalidating evidence.

**Evidence identity (K-1, R-2, R-6; Arnold's incompatibility #3).** A2 keys evidence by an opaque string, and the canonical C-14 key is still a draft.
* **Q-E1 Index only.** Is `evidence_id` (a 128-bit SHA-256 prefix over tenant and key) only an index, with `install` and `evict` comparing `canonical_key` inside the writer transaction (R-2)? At `d04d7e8` they do not compare it.
* **Q-E2 Field set.** Which fields form the key (K-1), and which belong to the bundle identity?
* **Q-E3 Fence.** Do the key schema version and the compiler revision join the install fence (R-6)?

Information needed: the K-1 decision, and A2's position on R-2 and R-6.
