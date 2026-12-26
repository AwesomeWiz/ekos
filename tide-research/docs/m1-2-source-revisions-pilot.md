# M1.2 experimental source revision foundation

This module is a contract-isolated in-memory pilot. Its identity, digest,
revision-generation, redelivery, changed-content, and conflict protocols are
provisional injection points. The reference repository is process-local; it does
not define durable storage, transactions across services, authorization, retention,
deletion, dependency invalidation, or a wire format. The unresolved owner decisions
remain listed in [the M1.2 decision package](m1-2-source-revision-decisions.md).

`SourceRevision` keeps tenant, provider system, provider instance, native source ID,
strategy-produced source and revision tokens, content digest, extraction identity,
the exact input bytes, opaque metadata pairs, and the full M1.1
`NormalizedExtraction`. That extraction retains original and normalized page text,
page boundaries, regions, blocks, and
offset maps. The pilot does not reinterpret those locators.

Every repository operation requires an explicit tenant. `get` takes both the source
token and exact revision token and never falls back to a latest revision. The
in-memory implementation keys records by tenant and both opaque tokens, is protected
against concurrent in-process mutation, and rejects conflicting immutable records.
It makes no cross-process durability or transaction guarantee.

`RevisionIngestor` requires caller-provided identity, digest, revision, same-content,
changed-content, and conflict strategies. The owner of those strategies determines
their semantics. The test suite supplies SHA-256 and fixture-specific tokens/policies
only as test choices; those do not establish a shared digest or canonical identity
contract. No default strategy is provided.

Diagnostics are typed for missing identity, invalid digest, conflicting revision
metadata, cross-tenant repository writes, missing exact revisions, and policy
rejections. An unknown token pair returns not-found. If the same pair is present
under another tenant, this in-memory reference implementation emits a cross-tenant diagnostic.
Production diagnostics and existence-disclosure behavior remain unapproved.
