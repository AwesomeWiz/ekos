# M1.2 · Source revision contract decisions

**Status: decision request only. Every item below is UNRESOLVED.** This package
proposes no approved source identity, revision, storage, digest, retention, dependency,
or authorization contract. Record an owner decision against each ID before M1.2
implementation. Existing A1-M0 r2 proposals remain proposals; in particular, S-1 is
still unresolved. See [C-02](tide-shared-contracts-proposed-v1.md#c-02--identity-fact-versions-and-source-provenance),
[A1-M0 r2 §12 and §15.3](a1-m0-r2-review/07-a1-production-interface-proposal-r2.md),
the [owner requests](a1-m0-r2-review/09-decision-requests-r2.md), and the
[M1.5 approval register](m1-5-approval-register.md).

For each decision, the listed alternatives are prompts for review, not recommendations
or an exhaustive set. Each owner should reply **approve** or **amend** with a
distinguishing case. Required reviewers should confirm compatibility in their area.

## Abhi — Canonical Identity

### M12-I1 · Canonical source identity tuple

- **Question:** Which fields identify one logical source across ingestion and consumers? Does the tuple contain tenant, source system, source instance, native ID, and any resource or repository qualifier?
- **Alternatives and consequences:** A source-qualified tuple supports multiple installations and native-ID reuse; a shorter native-ID tuple risks collisions; including resource identity may couple identity to ACL changes.
- **Required owner:** Abhi.
- **Required reviewers:** Arnold, Antony, Alen; affected source owners for native IDs.
- **Approval status:** **UNRESOLVED**.

### M12-I2 · Tenant, source system, instance, and native-ID treatment

- **Question:** How are aliases, case, whitespace, provider renames, installation moves, and native-ID reuse handled, and which of these values are identity-bearing?
- **Alternatives and consequences:** Preserve provider spelling and qualify by instance to avoid accidental merging; canonicalize aliases to a stable provider identity to support moves but require an authoritative alias map; case folding can merge distinct native IDs.
- **Required owner:** Abhi.
- **Required reviewers:** Arnold, Antony, Alen, and affected source owners.
- **Approval status:** **UNRESOLVED**.

### M12-I3 · Revision identity strategy

- **Question:** What identifies an immutable revision: a provider revision token, a source-local monotonic version, an internally minted ID, a content-derived value, or a combination?
- **Alternatives and consequences:** Provider tokens preserve native history but vary in guarantees; internal sequence IDs need durable serialization and atomic minting; content-derived IDs deduplicate bytes but conflate distinct source events unless source identity is included.
- **Required owner:** Abhi for shared identity; Arnold for minting and persistence.
- **Required reviewers:** Antony, Alen, affected source owners.
- **Approval status:** **UNRESOLVED**.

### M12-I4 · Content digest algorithm and representation

- **Question:** Which digest covers the exact source bytes, what algorithm and textual representation are used, and is it integrity metadata, revision identity, or both?
- **Alternatives and consequences:** SHA-256 lowercase hex is widely supported and keeps identity separate; a content-addressed revision makes identical bytes converge but requires a source-scoping rule; a provider checksum avoids re-reading bytes but may not be portable or trustworthy.
- **Required owner:** Abhi for shared digest representation; Arnold for stored bytes and verification.
- **Required reviewers:** Antony, Alen, affected source owners.
- **Approval status:** **UNRESOLVED**.

### M12-I5 · Canonical encoding ownership

- **Question:** Who owns the shared encoding for source and revision identity, and how is its schema/version negotiated with A2 and adapters?
- **Alternatives and consequences:** One shared module avoids producer/consumer drift but becomes a cross-component dependency; adapter-local encodings allow independent rollout but cannot safely define shared equality; opaque structured fields defer encoding until a boundary requires bytes.
- **Required owner:** Abhi.
- **Required reviewers:** Arnold, Antony, Alen.
- **Approval status:** **UNRESOLVED**.

### M12-I6 · Cross-tenant identity collision handling

- **Question:** Must tenant be part of the canonical identity, a separately enforced namespace, or both, and how are equal provider IDs across tenants handled?
- **Alternatives and consequences:** Tenant-qualified identity prevents cross-tenant equality but duplicates global provider identity; global identity needs strict tenant-scoped access and could make accidental cross-tenant joins possible; rejecting collisions can block legitimate reuse.
- **Required owner:** Abhi.
- **Required reviewers:** Antony, Arnold, Alen.
- **Approval status:** **UNRESOLVED**.

## Arnold — Storage and Revision Lifecycle

### M12-S1 · Immutable revision storage interface

- **Question:** What append/read interface stores exact revision bytes and metadata, and which component owns revision creation?
- **Alternatives and consequences:** A transactional blob store can atomically bind bytes and metadata but may constrain size/performance; external blob plus ledger metadata scales independently but needs a recoverable two-phase/orphan protocol; metadata-only storage cannot serve exact source bytes.
- **Required owner:** Arnold.
- **Required reviewers:** Abhi, Antony, Alen; source owners where provider retention applies.
- **Approval status:** **UNRESOLVED**.

### M12-S2 · Same-content redelivery

- **Question:** When the same source/revision and bytes arrive again, is the result a no-op, a new receipt/event, a new revision, or an integrity conflict?
- **Alternatives and consequences:** Idempotent no-op reduces duplicate storage but needs a stable identity and byte equality rule; recording each delivery preserves audit history but adds events; creating a revision treats delivery time as revision identity and increases churn.
- **Required owner:** Arnold.
- **Required reviewers:** Abhi, Antony, source owners.
- **Approval status:** **UNRESOLVED**.

### M12-S3 · Changed-content revision behavior

- **Question:** If bytes change under an existing source handle, what evidence causes a new immutable revision and what happens to the prior revision?
- **Alternatives and consequences:** Require a provider revision token to avoid inferred versioning but depend on provider quality; mint an internal revision on observed change supports weak providers but requires ordering and concurrency rules; reject changes without a new source handle protects immutability but can halt ingestion.
- **Required owner:** Arnold for lifecycle; Abhi for identity compatibility.
- **Required reviewers:** Antony, Alen, affected source owners.
- **Approval status:** **UNRESOLVED**.

### M12-S4 · Conflicting revision identity

- **Question:** What must happen when one canonical revision identity is presented with different bytes, digest, or immutable metadata?
- **Alternatives and consequences:** Reject and retain the original protects immutability but may require quarantine; replace violates immutable lookup; create a new internal revision preserves both but means the supplied identity was not sufficient.
- **Required owner:** Arnold.
- **Required reviewers:** Abhi, Antony, Alen.
- **Approval status:** **UNRESOLVED**.

### M12-S5 · Source dependency indexing (A1-M0 r2 S-1)

- **Question:** Which source or resource changes invalidate dependents; is there a source index or a merged record dependency; what old/new images and missing-source representation are required?
- **Alternatives and consequences:** Index immutable source references precisely but requires complete source change events; merge with record dependencies simplifies lookup but blurs trigger semantics; broad invalidation is conservative but can invalidate unrelated evidence. This covers Q-S1 through Q-S4 in A1-M0 r2 §15.3.
- **Required owner:** Arnold.
- **Required reviewers:** Antony, Abhi, Alen.
- **Approval status:** **UNRESOLVED**.

### M12-S6 · Transaction boundaries and rollback

- **Question:** Which writes are atomic across revision metadata, content bytes, digest, source change event, and dependency invalidation, and how are interrupted external-blob writes recovered?
- **Alternatives and consequences:** One transaction provides simple visibility but may require a single storage engine; staged blob write plus transactional manifest needs orphan cleanup/recovery; eventual asynchronous indexing must not expose a revision as complete before its bytes and dependencies are ready.
- **Required owner:** Arnold.
- **Required reviewers:** Antony, Abhi, Alen.
- **Approval status:** **UNRESOLVED**.

### M12-S7 · Retention, deletion, and tombstones

- **Question:** Can an exact revision be deleted, by whom, under what retention rule, and what durable tombstone or lookup behavior remains?
- **Alternatives and consequences:** Permanent retention preserves old citations but may conflict with provider/legal deletion; hard deletion reclaims bytes but makes old references unavailable; tombstones preserve identity/change history but need a defined payload and privacy boundary.
- **Required owner:** Arnold.
- **Required reviewers:** Antony, Abhi, Alen, source owners where required.
- **Approval status:** **UNRESOLVED**.

### M12-S8 · Exact revision lookup

- **Question:** What lookup accepts a source/revision reference, and what happens when it is unknown, deleted, corrupt, or ambiguous?
- **Alternatives and consequences:** Exact-only lookup prevents silent “latest” substitution but can return unavailable after retention; fallback to latest can serve the wrong bytes and stale citations; typed not-found/deleted/corrupt distinctions improve operations but may reveal source existence.
- **Required owner:** Arnold.
- **Required reviewers:** Abhi, Antony, Alen.
- **Approval status:** **UNRESOLVED**.

## Antony — Authorization and Resource Binding

### M12-A1 · Source-to-resource authorization binding

- **Question:** How does each tenant/source/revision resolve to the resource IDs checked by current policy, and can that binding change independently of bytes?
- **Alternatives and consequences:** Bind a resource per source revision for precise historical checks but duplicate mapping; bind per logical source and version the mapping separately but require resource-change invalidation; use connector-wide resources only if finer provider ACLs are proven irrelevant.
- **Required owner:** Antony.
- **Required reviewers:** Abhi, Arnold, Alen, affected source owners.
- **Approval status:** **UNRESOLVED**.

### M12-A2 · Cross-tenant isolation

- **Question:** Which boundary verifies tenant equality for identity, storage lookup, resource binding, source events, and authorization, including identical provider IDs in different tenants?
- **Alternatives and consequences:** Enforce tenant in every key and query gives defense in depth but requires all adapters to carry it; enforce tenant only through an outer namespace reduces repeated fields but makes boundary mistakes more severe; reject ambiguous mappings is safe but can reduce availability.
- **Required owner:** Antony for authorization; Abhi for identity.
- **Required reviewers:** Arnold, Alen.
- **Approval status:** **UNRESOLVED**.

### M12-A3 · Policy coordination during revision creation

- **Question:** Must ingestion pin or record a current policy view, and does an ingestion service account’s permission authorize only capture or also future user access?
- **Alternatives and consequences:** Record policy lineage at ingestion aids audit but cannot grant later read; authorize the requesting principal at ingestion limits capture but may omit service-managed sources; separate capture authority from reader authorization is clearer but requires two explicit decisions.
- **Required owner:** Antony.
- **Required reviewers:** Arnold, Abhi, Alen, source owners.
- **Approval status:** **UNRESOLVED**.

### M12-A4 · Source access revoked

- **Question:** After revocation, which operations stop immediately (ingestion, extraction, lookup, preview), and what response is visible to callers?
- **Alternatives and consequences:** Block all new access while retaining bytes for authorized principals supports shared-source use; purge bytes on revocation limits later recovery but can affect other valid grants; distinguish denied from absent operationally but may leak existence.
- **Required owner:** Antony.
- **Required reviewers:** Arnold, Abhi, Alen.
- **Approval status:** **UNRESOLVED**.

### M12-A5 · Old revision access after replacement or deletion

- **Question:** Does replacement change only the latest pointer, and when may an authorized principal continue reading an older revision or receive a deleted-revision result?
- **Alternatives and consequences:** Reauthorize each exact revision under current policy preserves historical access where allowed; inherit current logical-source ACL can revoke all history but may erase legitimate historical access; permanent denial after replacement simplifies stale-reference handling but discards history.
- **Required owner:** Antony.
- **Required reviewers:** Arnold, Abhi, Alen, source owners.
- **Approval status:** **UNRESOLVED**.

### M12-A6 · Authorization and dependency invalidation coordination

- **Question:** How do policy/resource-binding changes coordinate with Arnold’s source dependency invalidation so no stale dependent is treated as current after access changes?
- **Alternatives and consequences:** One shared atomic generation/fence gives a clear freshness boundary but requires coordinated writers; ordered outbox events support separate services but require lag handling and fail-closed reads; tenant-wide invalidation is conservative but can be expensive.
- **Required owner:** Antony for policy semantics; Arnold for persistence and invalidation.
- **Required reviewers:** Abhi, Alen.
- **Approval status:** **UNRESOLVED**.

## Decisions requiring joint approval

The following must be agreed across owner boundaries before an M1.2 production interface is designed:

- **M12-I1, I2, I3, I5, I6 with M12-A1, A2:** canonical tenant/source/revision identity must match authorization resource binding and tenant isolation. Abhi owns shared identity; Antony owns authorization binding; Arnold must confirm persistence and lookup feasibility.
- **M12-I3, I4 with M12-S1–S4, S6, S8:** revision identity, digest, redelivery, changed-content, conflict, transaction, and exact lookup semantics must agree end to end. Abhi owns shared identity/encoding; Arnold owns storage/lifecycle.
- **M12-S5 with M12-A6:** S-1 source dependency triggers and representation must coordinate with policy/resource changes and invalidation. Arnold owns indexing; Antony owns policy transition semantics; Abhi reviews references.
- **M12-S7 with M12-A4, A5:** retention/deletion must be consistent with revocation and old-revision access. Arnold owns storage lifecycle; Antony owns access behavior.
- **All decisions:** Alen reviews M1.2 pilot compatibility and tests; source owners approve provider-specific identity, revision, ACL, and retention assumptions where applicable.

No joint decision is recorded by this document. Approval status remains **UNRESOLVED** for every ID until the required owners explicitly decide it.
