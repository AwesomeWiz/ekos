# Canonical source identity ↔ TIDE temporal facts · compatibility specification

| | |
|---|---|
| Canonical schema | `github-source-v1`, Abhishikth, `feature/abhishikth-canonical-source-identity` at `5db9798f76c13863cc8790417384bfebe8da1b0e`, `backend/knowledge/source_identity.py` (blob `5a7853ca`) |
| TIDE side | `phase-2-arnold`: `tide/source_identity.py` (translator), `tests/test_source_identity_compat.py`, `tests/source_identity_vectors_github_source_v1.json` |
| Rule followed | No competing identity scheme. TIDE translates to the published keys and refuses what they do not determine |

## 1. Two kinds of identity, one resource

- **Canonical resource keys** (Abhishikth) name the enterprise resource: a repository, issue, commit or
  account of one connector binding. They are current-state identities, used for projections, retrieval
  and the graph.
- **TIDE tokens** name the subject of a temporal fact (`EntityId`, `github:<instance>:<kind>:<native>`). TIDE
  versions that fact in valid and transaction time (`fact_id`, `version`, `tx_from`/`tx_to`). A token says
  *what* the fact is about; the version says *what was believed, for when, as known when*.

Neither replaces the other. A canonical key is attached to a temporal fact by translation. Both are built from
the same provider-native ids under the same binding, so the translation is a pure function plus a binding, with
no lookup table.

## 2. Mapping (implemented, pinned by vectors)

The binding is `GitHubBinding(tenant, connector_id, repository_id)`; in Abhishikth's schema this is
`SourceIdentity(tenant, connector_id, repository_id, alias)`. `prefix` is the canonical repository key:
`github-source-v1:<q(tenant)>:github.com:<q(connector_id)>:repository:<repository_id>`, where `q` is
`quote(value, safe="")`.

| Resource | TIDE token | Canonical key | Notes |
|---|---|---|---|
| Repository | `github:<i>:repository:<repo>` | `<prefix>` | Native id must equal the binding's |
| Commit | `github:<i>:commit:<repo>:<sha>` | `<prefix>:commit:<q(sha)>` | Both repository-qualified |
| Issue | `github:<i>:issue:<id>` | `<prefix>:issue:id-<id>` | TIDE token has no repository: the repository the **fact version** places the issue in is passed (`located_in`) and must be the binding's |
| Pull request | `github:<i>:pull_request:<id>` | `<prefix>:pull_request:id-<id>` | As issue |
| Account | `github:<i>:account:<id>` | `<prefix>:account:<id>` | TIDE: one per instance; schema: one per repository, so one TIDE account maps to one key per bound repository |
| Resolution (`resolves`) | `github:<i>:resolves:<event>` (fact id) | none | The schema has no resolution edge; its issue and commit ends translate |
| — | none | `<prefix>:issue:number-<n>` | Refused: numbers are repository-local and change on transfer; TIDE keys issues by native id only |
| — | none | `readme`, `document`, edge keys | Refused: no temporal relation holds them |
| Jira project, issue | `jira:<i>:project:<id>`, `jira:<i>:issue:<id>` | none | No Jira canonical schema is published |

`<i>` is the TIDE instance id, `q(connector_id)`. This is exactly the schema's source-instance component, so
the ledger source instance is `github:<q(connector_id)>`. TIDE token components may not contain `:` or
whitespace; percent-encoding removes both and is reversible.

**Vectors.** `tests/source_identity_vectors_github_source_v1.json` holds 18 keys produced by *executing* the
published module from the git object (`python -I`, no edits). The vectors cover three bindings, including a
`:` and `/` in the connector id, spaces and `%`, and non-ASCII tenants. For each:
- TIDE translates to exactly the published key and back;
- `number-N` keys are refused.

A change to the published schema must fail these tests; nothing is re-keyed silently.

**End-to-end.** `test_every_identity_an_ingestion_stores_translates_and_round_trips` ingests through the GitHub
adapter, then translates every identity in every open fact version, and requires every round trip to hold.
Resolution facts are the only refusals, because the schema has no resolution edge.

## 3. The seven requested aspects

| Aspect | Canonical side | TIDE side | Compatibility |
|---|---|---|---|
| **Tenant and source-instance identity** | `tenant` (organization id), percent-encoded in keys; `source_instance = connector_id` "until equivalence is certified" | Tenant on every fact, scope and certificate; source instance `github:<instance>` on scopes, observations, certificates and change events | TIDE instance id = `q(connector_id)` (proposal 4.1). Two bindings are two source instances until certified equivalent, on both sides |
| **Stable provider-native ids** | `native_id()` requires a positive int; `issue_identity` prefers `id-N` | Facts keyed by native id (`github:<i>:issue:8042`); `verify_binding` checks the repository's native id on every sync (redirects followed within the origin; a recreated repository is refused) | Same ids. TIDE never uses the mutable alias or the issue number as identity |
| **Repository-qualified identities** | Every child key is repository-qualified | Commits are; issues, pull requests and accounts are not; the repository is a fact field (`project_id`), versioned in time | Translation takes the repository from the fact version (`located_in`). A transfer changes the canonical key, not the TIDE token (4.3) |
| **Connector bindings** | `SourceIdentity` from the verified repository response; `projection_id` refuses data that does not match the binding | `GitHubRepositoryAdapter(tenant, instance, owner, name, repository_id)`, `verify_binding()`, `BindingMismatch` marks the scope's gap | Same rule: the native repository id is the binding; the alias is display only |
| **Mapping versions** | `identity_schema = "github-source-v1"` in every projection's properties | Workflow mapping revisions (`WorkflowMapping.revision`, now in every issue version id: `<start>-<end>~<revision>`); `publish_mapping` changes the mapping generation | Different things. `GitHubBinding` refuses any `identity_schema` other than `github-source-v1`; a new schema is a new binding, never re-keying (4.5) |
| **Source provenance** | `projection_id`, `connector_id`, `repository_key` on every record | `SourceReference(source_id, version, resource_id)` on every fact version, covered by its content hash (L1); observation tickets and tombstones in `source_observations` | `GitHubBinding.provenance()` gives the identity schema, compatibility revision and binding to record next to a translated key |
| **Projection revisions** | `projection_id` = digest of schema, binding, data and connector name; `storage_id = github-source-v1:<projection>:<resource>` | A projection is a current-state snapshot. TIDE keeps history in versions, not projections | A projection id is provenance (which snapshot produced a node), never the identity of a temporal fact. The resource key part (`<resource>`) is what translates |

## 4. Unresolved source-instance mapping decisions

These are proposals for Abhishikth (identity owner) and Antony (authorization keyed by source instance). None is
decided by this document.

1. **TIDE instance id = percent-encoded `connector_id`.** Proposed, and implemented in the translator only. The
   adapters still take an instance id from configuration. Needs Abhishikth (identity), and Antony, because ACL
   certificates and A3 scopes name source instances.
2. **Equivalence of bindings.** Both sides treat two connectors on one repository as two sources. Who certifies
   equivalence, and what a merge does to history, is open. TIDE would need a scope move with an audited
   transfer of observations, not a re-key.
3. **Repository transfers.** GitHub documents a 301 for a transferred issue but not whether its `id` survives.
   TIDE does not infer continuity: the scope stays uncertified until an operator resolves the issue
   (`departed@t`). The canonical key changes with the repository. Decide whether a confirmed transfer links the
   two canonical keys.
4. **Account scope.** Instance-scoped in TIDE, repository-scoped in the schema. A TIDE account is one subject
   across repositories; the schema keeps one node per repository. Decide whether the graph should also have an
   instance-level account (TIDE would map to it 1:1), or keep the 1:N mapping.
5. **Identity schema on the binding.** Proposed: a binding carries `identity_schema`; changing it is a rebind
   (new binding, fresh observation period, old keys retired), never an in-place re-key.
6. **`number-N` fallback.** The schema accepts issues without an `id`. TIDE refuses them (an issue number is
   repository-local and changes on transfer). Proposed: the schema marks `number-N` keys as non-temporal.
7. **Host.** The schema fixes `github.com`. GitHub Enterprise Server needs the host in the key; TIDE's translator
   refuses other hosts until then.
8. **Jira.** No canonical Jira schema exists. If one is added, the issue key should not contain the project: TIDE
   keeps the project as a versioned field, and a move must not change the issue's identity. That Jira keeps the
   issue id across a move is to be verified against Atlassian's documentation before relying on it.
9. **Partitions of two sources (A1 Q-C1).** TIDE's `<unscoped>` and `*` partitions are not source-qualified, so
   only one GitHub repository can be registered per tenant today. See the A1-M0 r2 decisions, R-5.

## 5. What is guaranteed now

- A TIDE fact never changes identity when its repository is renamed, its issue number changes or its key
  changes: native ids only.
- Every identity the GitHub ingestion stores translates to the published key, round-trips, and agrees with
  vectors generated from the published code.
- Anything the published schema does not determine is refused, never guessed: other instances, other
  repositories, issues without a located repository, number keys, readme and document resources, Jira, other
  schemas and other hosts.
