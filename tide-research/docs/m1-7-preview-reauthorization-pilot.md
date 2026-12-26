# M1.7 preview-time reauthorization pilot

`document_pilot.preview` adds immutable `PreviewRequest` and `PreviewSession`
bindings for tenant, exact source/revision, citation, extraction, source locator,
optional derivative and derivative locator, exact parent lineage, preview request
metadata, and a reference to the original answer-time authorization decision.
That original decision reference is correlation metadata only. It is never used as
proof of current access.

`PreviewService.preview` requires the request to match the supplied immutable
citation exactly. It invokes M1.5 authorization for preview and exact source access
before citation resolution. For derivative citations it independently checks
derivative access and lineage traversal, passing the declared parents to the
adapter. The M1.6 resolver then rechecks citation/source/derivative authorization
and validates the exact source revision, extraction, locator, and derivative
mapping. Before returning the excerpt, M1.7 reauthorizes preview, source, and any
derivative and lineage resources again at the pilot release boundary. Every
decision must be an explicit allow for the exact context policy version. Missing,
denied, indeterminate, malformed, mismatched, unaudited, or failed checks return no
session and no excerpt.

Preview sessions bind the exact request resource and subject. `preview_session`
rejects a changed tenant, subject, citation, revision, locator, derivative, or
lineage, and performs fresh authorization for an accepted replay. A successful
session contains no excerpt; an excerpt appears only in the corresponding
successful `PreviewResult`. No latest lookup or revision substitution exists.
M1.5 audit records capture each check's typed resource, action, adapter version,
outcome, policy version, and lineage references without source content. Session
and diagnostic records contain no excerpt.

## Revocation assumptions and limits

The pilot guarantees a fresh adapter invocation at each listed check and rejects
any uncertain outcome. It does not claim real-time revocation. The adapter must
provide current policy state and accurately identify the policy version evaluated.
The in-memory audit sink and repositories are not durable. Checks are separate
calls, not one atomic policy/resource snapshot, and there is no distributed seal
transaction. A revoke can race with the final return after the last adapter call.
The service can reject session reuse under a different identity when requests pass
through it; it cannot recall content already delivered or prevent a client from
copying a previously returned excerpt.

The preview boundary is isolated and replaceable. It does not authenticate
subjects, store policy state, implement production release/dispatch sealing, or
establish Antony A3/C-17 compatibility. Antony owns authorization, policy lineage,
parent/source relationship semantics, current-policy timing, and the true release
linearization point. A1-M0 r2/N-4 still distinguishes A1's policy consistency
recheck from A3's release authorization; N-1, N-5 and O-23 remain unresolved.
Abhi and Arnold's source/resource/revision identity, serialization, storage and
lifecycle decisions also remain provisional; canonical source identity and
document revision/extraction/derivative identities are not interchangeable.

Production migration requires Antony's approved context/resource/action and
policy-version contract; parent/derivative rules; a durable current-policy source;
atomic or otherwise specified release-time reauthorization and revocation
semantics; approved tenant/resource replay protection; safe outward diagnostic
mapping; durable privacy-reviewed audit behavior; and integration that routes all
preview paths through the approved gate. The current implementation is an
experimental adapter only.
