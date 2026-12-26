# M1.6 authorized citation pilot

`document_pilot.citations` defines immutable `CitationRecord` values with a
separate opaque citation identity, tenant, exact source identity and revision,
extraction identity, M1.3 source locator, optional M1.4 derivative identity and
derivative locator, exact parent lineage references, and creation metadata. No
latest-revision lookup or substitution is performed.

`CitationResolver` uses the exact `SourceRevisionRepository.get(tenant, source,
revision)` interface and validates the citation's extraction identity and source
locator against that exact extraction. Page, region, and text-block excerpts are
sliced only from validated original extraction text at the resolved original
offsets. Missing source, unknown exact revision, stale locator, ambiguous locator,
wrong extraction, broken derivative lineage, and unavailable mapping have
structured distinct diagnostics. No excerpt is synthesized.

Before reading source records or returning citation metadata/content, resolution
requires an explicit allow for the citation resource and exact source revision
resource through M1.5. Derivative citations additionally require an independent
allow for the derivative resource, carrying the supplied parent lineage to the
policy adapter. The resolver then verifies that this lineage exactly matches the
stored derivative, checks parent-first traversal, and requires a preserved mapping
from the derivative locator to the exact source locator. A missing/invalid,
denied, indeterminate, or failed authorization returns `INACCESSIBLE` with no
source identity, revision, locator, lineage, or excerpt. Citation diagnostics and
M1.5 audit records contain no source content or policy exception text.

The pilot currently resolves derivative citations to an excerpt from the mapped
original source revision. M1.4 does not retain derivative output extraction text,
so this module cannot produce a derivative-native excerpt. A derivative locator is
an opaque pilot token; no page, region, or block mapping is invented. If a
transformation has unavailable mapping, citation resolution reports that as
invalid/unresolvable rather than treating the original locator as a derivative
locator.

## Provisional assumptions and unresolved contracts

Citation identity tokens, source/revision identity, extraction identity, locator
encoding, derivative identity, and mapping semantics remain pilot-local and
provisional. The canonical identity assessment explicitly distinguishes source,
resource, projection, document revision, extraction, and derivative identities;
none are interchangeable here. No provider or shared A1 identity is inferred.

Abhi's and Arnold's M1.2 identity/revision/digest/storage decisions remain
unresolved. Abhi's shared canonical encoding and source/resource mapping decisions
also remain open. Antony owns authorization semantics: the M1.5 adapter contract
does not establish production identity verification, current-policy freshness,
source/derivative relationship policy, historical revision access, or release-time
reauthorization. A1-M0 r2 remains a proposal: C-17/N-4 places release authorization
at A3's seal; §9.2 describes only an A1 consistency recheck; N-5 requires sanitized
public refusal handling. This pilot does not claim compatibility with Antony's
A3/C-17 implementation and does not amend those decisions.

Migration requires owner-approved citation identity and serialization, source and
revision mapping, derivative-native extraction/locator contracts, source locator
stability/retention rules, and citation lifecycle semantics. Antony must approve
which citation/source/derivative resources are checked, how parent inaccessibility
affects each operation, how policy changes/revocation are rechecked before content
release, and how public missing/invalid/inaccessible outcomes are sanitized.
Integration must route every citation and preview path through the approved
authorization and release boundary. The current resolver is an in-memory research
adapter, not a production content-serving, audit-retention, authorization, or
revocation system.
