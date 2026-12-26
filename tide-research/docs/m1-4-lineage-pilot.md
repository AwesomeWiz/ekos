# M1.4 experimental parent/derivative lineage pilot

`document_pilot.lineage` adds immutable, process-local lineage records. A derivative
has its own opaque `DerivativeIdentity`; its source, exact revision, extraction,
parent source revisions, and parent derivatives remain separate typed references.
Parent tuples express multiple-input transformations explicitly. The pilot never
uses content similarity to create a relationship.

Every record carries transformation type and immutable string-pair metadata,
extractor/tool identity and version, optional configuration digest, ordered input
content digests (one per parent), output content digest, and creation time/actor.
All tokens and digest formats remain provisional; callers own their strategies.
Records carry no parent permissions, authorization claims, or source content.

`InMemoryLineageRepository` checks exact tenant-scoped source revision and
extraction references, derivative parents, duplicate identity, transformation
shape, and cycles before a single locked insertion. A failed validation leaves
repository state unchanged. Traversal is deterministic depth-first, parent-first;
derivative parents are ordered by opaque derivative token. Diagnostics distinguish
missing parent lineage from malformed/cross-tenant lineage and wrong exact revision.
This is an in-process reference implementation, not durable or distributed atomicity.

Locator mappings are explicit. A preserved mapping must include both derivative
and original source locators; the original locator is validated against its exact
source revision. When mapping is unavailable, the record requires a limitation
description and disallows fabricated locators. The pilot does not synthesize page,
region, or offset correspondences. Derivative-side locator resolution remains a
provisional reference because this pilot does not store derivative extraction
content.

Unresolved contracts include canonical and persistent derivative identity,
serialization, digest algorithms and semantics, tool/configuration identity,
multi-parent ordering semantics, creation metadata schema, durable transaction
and concurrency behavior, lifecycle/retention, locator mappings for each
transformation, and production diagnostics. Lineage does not confer authorization;
production authorization and preview reauthorization are not implemented. The
M1.2 identity/revision decisions remain unresolved and M1.3 locator semantics are
unchanged. No A1, A2, A3, Oracle, fixture, or compiler contracts are changed.
