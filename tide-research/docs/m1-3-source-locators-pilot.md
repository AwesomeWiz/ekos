# M1.3 experimental source locators and provenance

`document_pilot.locators` is a provisional in-memory layer over M1.1 normalized
extractions and exact M1.2 `SourceRevision` objects. Every locator carries tenant,
opaque source token, and exact revision token. A page locator names a page ID/index;
region and text-block locators can name an explicit target ID or provide a span that
must resolve to exactly one target. Overlapping spans with more than one containing
target are rejected as ambiguous. Repeated text at separate offsets remains distinct.

Offsets are zero-based, half-open Python string character offsets. `ORIGINAL` spans
are checked against source extraction text; `NORMALIZED` spans are checked against
M1.1 normalized text. Every successful resolution returns both coordinate ranges by
using that page's existing `PageOffsetMap`; no map crosses a page. Page locators
resolve to the complete original and normalized page text.

Each `LocatorProvenance` records its locator, extraction identity, and both mapped
ranges. `EvidenceProvenance` holds an ordered tuple and does not merge or deduplicate
links. Validation re-resolves every link against the exact supplied revision and
rejects tenant/revision mismatch, absent page/target, malformed extraction, bad
offsets, ambiguity, or provenance disagreement with typed diagnostics.

`LocatorEncoder` is a provisional replacement seam. `ProvisionalJsonLocatorEncoder`
is a local deterministic JSON encoding used by this pilot; it is not an approved
canonical identity codec, cross-component wire format, or persistence contract.
Identity and revision decisions remain those marked unresolved in the M1.2 decision
package. Production authorization, dependency invalidation, preview reauthorization,
retention, and deletion are outside this module.
