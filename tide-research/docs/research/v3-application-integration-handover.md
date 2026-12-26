# Application integration handover

## Active contracts

The frontend uses VITE_API_BASE_URL and VITE_API_PREFIX. The default path prefix is /api. Send a bearer token after POST /login. GET /profile now includes organization_id for per-tenant UI state. POST /logout acknowledges sign-out. Clearing local credentials does not revoke a JWT elsewhere.

| Route under /api | Scope and result |
| --- | --- |
| GET /users and /users/roles | Administrator only. Organization users and application roles. |
| POST /users and PUT /users/{id} | Administrator creates an account or sets role_id and status. The server checks organization and self-lockout. |
| GET /connectors | connectors/read. Returns visible registrations with name, provider type, stored status and optional configuration.last_sync. |
| POST /connectors, PUT and DELETE /connectors/{id} | connectors/manage. The new client sends name and type on create and name alone on edit. Removal needs confirmation and returns 204. |
| POST /connectors/{id}/test and /sync | Separate test and sync permissions. Check status plus indexing.status. GitHub returns repository, default_branch, branches, commits and issues. Generic ingestion exposes records_processed, documents_indexed and graph_nodes_updated. Counts depend on provider adapters. Do not add them together or infer completeness. |
| POST /chat | Existing gated message, previous_message and detail. Controlled GitHub evidence can now include author, authored_at, committed_at and state. The UI sends the prior question only on supported cited follow-ups. |
| POST /search and GET /search/status | Existing authorized search by query and top_k from 1 to 20. Collection count is scoped. |
| GET /graph | Existing GitHub scope filters and post-read verification. Directed edges reference node IDs. No unrestricted expansion endpoint. |
| POST /workspace/suggest | Authenticated connectors/read in controlled development. JSON query of 2–64 characters. Returns up to eight objects with id, title, repository and kind. The id is the eligible document locator. |
| POST /workspace/attachments | Same controlled gate. Multipart conversation UUID, question and repeated files. GET /workspace/attachment-limits supplies per-type and aggregate budgets. Returns matching excerpts, locators, revision, digest, inventory and no graph context. |
| POST /workspace/validate | Also requires Administrator. Same input. The library uses the inventory only. |
| GET /workspace/operations | Administrator only. Returns database and backend reachability, environment, model and embedding names, controlled mode and PDF package discovery. No probe of generation capability. |

The explicit local V3 launcher instead allows snapshot-bound suggestions and request-local chat inspection only. Otherwise the three controlled POSTs require development, demo mode, controlled conversation and the separate V3 provider flag off. Suggestions share controlled_catalog with the existing controlled answer route. Source scopes, projection bindings, resource membership and tenant are checked before indexing. EligibleIndex receives only filtered records. Its complete count refers to the returned bounded input, never provider completeness. Alias scoring occurs after filtering and current grants are checked again before return. A stale or absent grant yields no candidates. An unavailable catalog yields 503. The client debounces by 250 ms and aborts superseded requests. Selection inserts text and retains a typed UI reference. It does not force the compiler to accept a candidate or silently redirect execution. Exact ID-bound multi-entity prompting remains open.

A match carries title, snippet, source, entity_type, locator, revision and sha256. The inventory includes name, bytes and units. PDF identities use Arnold's DocumentRef, DocumentStore and extraction locators. Text digests and line or row labels are ephemeral references only. The user and tenant come from the authenticated session. The submitted UUID cannot open any other session because the API accepts no stored references. Admin preflight never authorizes shared content. Raw text and Markdown are treated as inert input. See [upload limits and worker restrictions](../../../docs/attachment-review.md). Use only controlled files.

## Required coordination

These are integration requests. They describe work still to agree, and are absent from the current API.

| Owner | Required contract | Denial and proof |
| --- | --- | --- |
| Arnold | Promote the pinned physical extractor and geometry package to an installable dependency. Provide ingest and replace by authenticated source instance, document ID, prior revision and digest. Return canonical revision, extraction status, page/cell locators and observed epoch. Provide bounded provider sync receipts by connector, publication and per-type counts. | Reject stale prior revisions, partial or over-budget input. Verify idempotent replay, replacement, locator parity, independent tenants and provider clocks. |
| Arnold and Antony | Define authorized, bounded graph neighbors by source-qualified node, relationship filter and opaque continuation. Return eligible node labels, source URLs, edge direction and truncation. Resolve author versus committer attribution. | Reject expired continuations and recheck every edge endpoint after reads. Test mixed grants, renames, revocation and protected aliases. |
| Antony | Supply a document authorization service for list, preview, update, publish, withdraw and retention deletion. Bind organization, recipient, revision, complete contributor chain and current grants. Provide admin-scoped audit and job cursors with safe counts, state and retryability. | No unauthorized preview or counts. Exercise cross-tenant requests, concurrent withdrawal, stale publication, replay, expiry and C-17 release. No role-only source grants. |
| Antony and application team | Approve a credential vault reference, endpoint allowlist, service health policy, session revocation and isolated file execution limits. | No secrets returned or logged. Test disabled principals, malformed files, resource pressure, expired sessions and remote admission denial. |
| Abhishikth and Arnold | Define typed selected-resource references for the compiler and a separately certified eligible catalog provider for production autocomplete. | Re-resolve each selected locator and fail closed on ambiguity, missing grants or changed projections. No wildcard coverage inference. |
| Alen | Independently replay the browser checks, provider workloads, resource limits, accessibility and latency samples against the reviewed revision. Review production A1 AC-1 through AC-11 and the independent Oracle gate. | Preserve frozen expectations. Report separate fresh and guarded results and stop on unexplained differences. |

The known cross-source wildcard coverage issue, P-14, P-17, C-09 safeguards, certified snapshots and composite release remain outside this UI change. Production A1, guarded A3, A4, remote inference and public enterprise delivery remain closed.
