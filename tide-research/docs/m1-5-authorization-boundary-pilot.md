# M1.5 experimental authorization boundary pilot

`document_pilot.authorization` defines a replaceable policy adapter seam for
document ingestion, exact source revision access, derivative access, lineage
traversal, citation resolution, and preview. Each operation supplies an explicit
`AuthorizationContext`, typed `ResourceIdentity`, action, and (where relevant)
exact `LineageParent` references. Source, revision, extraction, and derivative
identity values remain distinct. An adapter decision must identify the exact policy
version it evaluated; a missing or mismatched policy view cannot allow access.

The boundary supports `ALLOW`, `DENY`, and `INDETERMINATE`. Only a well-formed,
explicit `ALLOW` for a well-formed same-tenant request returns `allowed=True`.
Missing context or adapter, malformed/ambiguous resources, action mismatch,
cross-tenant references, adapter identity/version errors, malformed results,
policy-version mismatch, policy exceptions, and audit-sink failure all deny access.
Adapter exceptions and uncertain/malformed policy results are represented as
indeterminate outcomes with generic reason codes. Audit persistence failure changes
the result to deny and marks `audit_recorded=False`.

Derivative requests are independent policy evaluations. The declared source and
derivative parents are passed to the adapter so it can evaluate relevant resource
relationships and explicitly deny when a parent is inaccessible. The boundary
does not infer, copy, or inherit parent permissions and does not impose a universal
deny-only parent rule. Multiple parents are carried as an explicit ordered tuple;
policy meaning and ordering remain owner decisions.

Audit records contain a pilot decision identifier, typed resource identity, tenant,
action, adapter ID/version, outcome, reason code, exact lineage references, and
limited evaluation metadata (context ID, context policy version, parent count).
They do not contain source content or adapter exception text. `InMemoryAuditSink`
is process-local and non-durable. Adapter-supplied reason codes are internal
structured diagnostics, not public response text; a production boundary needs an
approved sanitized outward mapping.

## Provisional interfaces and fixtures

All interfaces and behavior here are provisional. No compatibility with Antony's
A3/C-17 implementation is claimed. The research `tide.model.AuthorizationContext`,
`tide.visibility.ReadPolicy`, evaluator, and `tests/at01_policy_adapter.py` are
research contracts/fixture bridges: the adapter replays synthetic fixture grants
into a local test resolver and is not an authenticated production policy adapter.
Likewise, A1-M0 r2 and `m1-5-transaction-and-policy.md` are proposals/research
material, not approved production contracts. This pilot does not modify their
decisions.

Antony's unresolved ownership includes authenticated subject and tenant binding,
role/membership and provider ACL reconciliation, resource/action semantics,
explicit deny precedence, policy publisher lineage and durable epoch/version
rotation, behavior for unavailable policy, source and derivative relationship
semantics, current authorization of historical revisions, and dispatch/release
reauthorization at the C-17 seal and its revoke linearization point. In particular,
N-1, N-3, N-4, N-5, and O-23 remain unresolved in the A1-M0 r2 review materials.
The pilot's action names and `ResourceIdentity` fields do not resolve those items.

Migration requires Antony to supply an approved adapter/context/resource contract
and policy version authority, plus decisions for whether each operation authorizes
source, derivative, lineage, citation, and preview independently; how parent
inaccessibility affects each operation; how multi-parent relationships are
evaluated; and where freshness is revalidated before content release. Integration
must route every protected read through that approved boundary and define durable,
privacy-reviewed audit retention and sanitized outward outcomes. The current
boundary does not authenticate callers, persist policy state or audit records,
serve content, prevent bypass by unintegrated call sites, or provide production
revocation races, dispatch sealing, preview controls, or authorization inheritance.
