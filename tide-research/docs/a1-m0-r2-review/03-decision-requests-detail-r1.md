# A1 decision requests (r1) · for Abhishikth, Arnold and Antony

From Alen. Base: `phase-2-integration` at `6fbac88`. Full text: `tide-research/docs/a1-production-interface-proposal.md` revision r1, on `feature/alen-production-a1` (not published). Section numbers below refer to that document.

**How to read this:**
* Every "Recommendation" is Alen's proposal. Alen has endorsed it for submission, but it is **not** an approved shared contract.
* Every item's owner decision is **Awaiting**.
* Please reply **approve** or **amend** for each item. For an amendment, give one case that distinguishes your version.

Throughout, installation stays disabled and all four provisional C-09 membership guards stay in place.

**A1-M1 gate.** A1-M1 (key, codec, digest) does not start until these rows are decided: A-1, A-2, A-3, A-4, A-10, N-1 and N-2 (§13).

---

## 1. A-2 · Canonical key fields
**Approving owners:** Abhishikth, Antony. **Owner decision:** Awaiting. **Gates:** A1-M1.

**Current proposal (§5.1):**
- The key fields are `key_schema` (`a1-key-v0`), `tenant`, `principal_id`, `resource_universe`, `template`, `template_version`, `params`, `valid_selector`, `known_selector`, `mapping{scope, revision, digest}`, `data_lineage` and `authority_lineage`.
- The policy epoch, the generations, the resolved point and the snapshot are bundle identity, not key fields.

**Competing reading (C-14):** `{tenant, principal_id, template_id, template_version, canonical_params, valid_mode, fixed_t_or_null, tx_mode, fixed_s_or_null, semantic_mapping_ref?, key_schema_version}`. This has no resource universe and no lineages.

**Affected interface:**
- the A1 key encoder;
- `EvidenceDraft.canonical_key` and `Maintenance.lookup`/`reusable`, which compare by equality;
- A3 key construction, which must produce identical bytes.

**Without a decision:**
- A3 may build different keys, so every lookup would miss.
- Without the resource universe, a result computed under a narrowed scope could match a request covering everything the principal can read. `Session.ports` forbids exactly that.
- Without the lineages, a restore or an unrelated publisher at an equal epoch could match old keys.

**Recommendation (not approved):** the closure field set (§5.1).

## 2. A-3 · Canonical encoding and surrogate handling
**Approving owner:** Abhishikth. **Owner decision:** Awaiting. **Gates:** A1-M1.

**Current proposal (§5.2, amended in r1):**
- Every identity and digest byte sequence is Python `json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)`, encoded as ASCII. Keys are sorted by unescaped code point, hex digits are lowercase, and characters above U+FFFF become surrogate-pair escapes.
- A1 refuses (`invalid_input`) any string containing a surrogate code point, U+D800 to U+DFFF, whether lone or paired.

**Competing reading:** literal UTF-8, as `store_codec.canonical` does. That function is used for ledger storage, not identity.

**Findings:**
- `validate_identifier` accepts surrogate code points.
- A lone surrogate makes the literal UTF-8 encoding raise.
- A Python string holding the two code points U+D83D and U+DE00 escapes to the same bytes as the single character U+1F600. Two distinct identifiers would share one key. Verified on CPython 3.13.
- So refusing only lone surrogates is not enough. Every surrogate code point must be refused.
- Opaque IDs are never normalized: "café" with precomposed U+00E9 and "cafe" followed by the combining U+0301 remain distinct.

**Affected interface:** key bytes, `key_digest`, the payload, metadata and bundle digests, and shared test vectors.

**Without a decision:** digests depend on the encoding, and current all-ASCII fixtures would not reveal a mismatch. Switching later requires a key-schema bump and a rebuild of every stored key.

**Recommendation (not approved):**
- Use ASCII escapes, which matches the C-08 v2 proposal and the mapping digest.
- Refuse all surrogate code points.
- Separately: should `validate_identifier` reject them too?

## 3. N-1 · Durable authorization lineage
**Approving owners:** Antony, Arnold. **Owner decision:** Awaiting. **Gates:** A1-M1 (key field).

**Current proposal:**
- The `PolicyPin` protocol has `context`, `authority_lineage`, `resource_universe` and `authorize(...)`.
- A missing lineage gives `authority_mismatch`. **Every production compile refuses today.**

**Current state:** `PinnedRead` has no lineage, and its epochs are in-process counters. The closure says: "The production resolver has no such durable policy identity."

**Competing readings:** (a) reuse the ledger `lineage_id`; (b) a separate lineage minted by the publisher.

**Affected interface:** `PolicyPin` (A3), the key, `metadata.policy`, the install fence and the C-17 seal.

**Without a decision:** A1 refuses everything, or a placeholder would let unrelated policy histories at the same epoch collide.

**Recommendation (not approved):**
- Option (b): an opaque lineage minted by the publisher, stored with `policy_epoch` in one writer transaction, and rotated on restore and on any publication that does not continue the previous one.
- If the team prefers (a), the contract must state that data and policy lineage are identical, and that restore rotates both.

## 4. R-1 · Metadata storage
**Approving owners:** Arnold, Abhishikth. **Owner decision:** Awaiting. **Gates:** installation.

**Current proposal:**
- `CompiledEvidence{draft: EvidenceDraft, metadata: EvidenceMetadata, installable: False}`.
- The metadata carries what `EvidenceDraft` loses: the key digest, bundle identity and generation vector, sources, ACL resources, coverage, mapping, policy lineage, expiry, accounting and a digest.

**Competing readings:** (a) one metadata column plus its digest; (b) separate tables per dependency kind; (c) no storage. I reject (c).

**Affected interface:** `EvidenceDraft`, the `evidence` migration, `Maintenance.install`/`lookup`/`reusable`, and A3 reuse.

**Without a decision:** installation stays disabled. Enabling it with today's draft would let reuse ignore lineage, expiry and source versions (I5).

**Recommendation (not approved):**
- Option (a), with the digest verified on read.
- `reusable` also checks lineage, compiler revision, expiry and full-key equality.
- Move to (b) only if measurements require it.

## 5. R-2 · Full-key comparison on install
**Approving owner:** Arnold. **Owner decision:** Awaiting. **Gates:** installation.

**Current state:**
- `evidence_id` is 128 bits of SHA-256.
- The table has `PRIMARY KEY (tenant, evidence_id)` and `UNIQUE (tenant, canonical_key)`.
- `install` and `evict` delete by `evidence_id` without comparing keys.

**Competing reading:** rely on the hash alone.

**Affected interface:** `Maintenance.install`, `Maintenance.evict`.

**Without a decision:** this contradicts C-14. A collision silently replaces or evicts another key's entry. That is a lost entry, not a wrong answer.

**Recommendation (not approved):** compare the stored `canonical_key` inside the writer transaction. A mismatch writes nothing. Add a test that injects a collision.

## 6. R-5 and R-8 · Complete temporal coverage
**Approving owners:** Arnold, Abhishikth. **Owner decision:** Awaiting. **Gates:** A1-M4, A1-M6 and installation.

**Current proposal (§9.7, new in r1):** certify exactly the rows the reader returns and B0 uses. The certificates required, by category:

| Template | Category the reader returns | Certified today | Required (recommendation) |
|---|---|---|---|
| Ownership | O1 effective and O2 observed rows for S | `ownership/S` | `ownership/S`; a valid-time interval for O1 |
| List and Count | M1 effective in P; M2 observed in P | `issue/P` | `issue/P`; valid time for M1 |
| | M3 effective with no project; M4 observed with no project | **none** | `issue/<unscoped>` of P's source instance; valid time for M3 |
| | M5 observed in another project Q (same instance) | **none** | every `issue/Q` of the instance, or a whole-relation certificate for that instance |
| | M6 effective in another project Q | not returned | none under interpretation A; **P-14-dependent** under B |
| | M7 other instances; M8 non-issue kinds | returned, then dropped by B0 | none |
| Resolvers | R1 issue rows for I | `issue/I`, or a fallback on the partitions of rows already found | `issue/I`, or every issue partition of the instance. The fallback cannot exclude an uncertified alternative assertion |
| | R2 resolves; R3 commit-with-author; R4 authors | `resolves/I`, `commit_with_author/*`, `author/*` | same, with valid time; R3 also proves missing join partners absent |

**What every certificate binds:**
- tenant, **source instance**, relation and partition;
- transaction-time watermark covering `known_epoch`;
- valid-time interval covering `t` for effective categories;
- lifecycle completeness;
- mapping authority, for membership;
- reconciliation generation.

Expired, incomplete or stale certificates never prove emptiness. A missed move decertifies both partitions over the affected valid-time range. For NOW, the valid-time interval must cover `[t, expiry)`.

**Findings:**
1. The `coverage` and `scope_partitions` tables are keyed by `(tenant, relation, partition_key)` with no source instance. `<unscoped>` and `*` are tenant-wide and owned by a single scope, so two connectors cannot each certify their own project-less issues.
2. The issue reader does not check M3, M4 or M5.

**Competing reading:** keep project-only certification and document the gap.

**Affected interface:** `CertifiedView.coverage_ref`, `IssueSnapshot.covered_relations`, the readers, A1 coverage dependencies and A3 `scope_complete`.

**Without a decision:** an exact List or Count can rest on project-less or observed rows that were never certified, and A1 cannot detect that false exact. NOW and LATEST stay unavailable.

**Recommendation (not approved):**
- The table above, plus source-instance-qualified partitions and `coverage_ref` exposed by the view.
- A1 refuses `uncertified_view` when a required certificate is missing, and refuses NOW and LATEST until R-8 exists.
- Expect List and Count over the current fixtures to be refused once this is enforced.

## 7. A-9 · Membership structure check
**Approving owners:** all four (P-14 owners). **Owner decision:** Awaiting. **Gates:** A1-M3.

**Current proposal:** A1 asserts that each membership atom is an `issue` fact for the row's issue, with `project_id == P` and `time_basis == effective`.

**This check does not resolve P-14.**
- It only inspects atoms that B0 has already placed in an exact result.
- Under interpretation A (an effective assertion in Q does not negate support in P) and under interpretation B (it makes the result `insufficient_data`), every such atom is an effective assertion in P.
- Under B the conflicting case is never exact, so A1 never receives it.
- The check therefore accepts and rejects exactly the same inputs under A and under B. It does not change B0, the reader, the oracle or any expectation.
- The P-14 decision stays with all four owners. Both regression cases are kept. A-versus-B differences in joint replay remain versioned regressions, not A1 defects.

**Competing reading:** no check, so A1 trusts B0 completely.

**Affected interface:** A1 structural checks, `inconsistent_result`, and the A1-M3 tests.

**Without a decision:** a B0 or reader defect that admits a Q-project or observed atom would be compiled into evidence and caught only by the oracle comparison.

**Recommendation (not approved):** add the check.

---

The Windows line-ending proposal for the AT01 fixtures is in a separate document for separate team review: `04-windows-eol-proposal.md`.
