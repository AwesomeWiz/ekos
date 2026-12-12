# Phase 2 security integration review

## Architecture and ownership

A connector reads a source under a service identity. Arnold's store must bind each imported fact, relationship and immutable source version to a tenant and its required read resources. Abhishikth's B0 evaluator answers four bound templates over a certified snapshot. It authorizes facts and supporting sources before joins, projection and counts. Alen's A1 compiles evidence and predicate guards. Arnold's A2 tracks changes including newly matching facts. Antony's A3 decides whether a principal may receive a fresh or stored result at a particular release point. Abhishikth owns A4 admission. Product responsibilities include identity binding, public response contracts, evidence inspection and approval gates. The production pipeline requires interfaces from each owner.

Reviewed the v1.0 research specification, the v2.0 master specification and r2 decisions at Alen's commit 01c79be. The local research baseline imports the exact evaluator, fixtures and tests from Abhishikth's commit 3694bc1. [Specifications and decisions](https://github.com/AwesomeWiz/ekos/tree/01c79be002482911584753aad4b7839f8724b19b/docs/phase%202) · [Research handoff](https://github.com/AwesomeWiz/ekos/tree/3694bc1daeb96163f2ec2bf6111d4d9d11127bdb/tide-research/docs)

## Authorization model and threat analysis

| Exposure | Decision and acceptance evidence |
| --- | --- |
| A bearer can supply another tenant, role or principal | Bind tenant and subject from a verified identity and current membership. Test identical native IDs across tenants and subjects with identical roles but divergent direct ACLs. |
| A connector can see more than its user | Keep source ACL authority and identity mapping per connector instance. Treat missing coverage, freshness or identity mapping as unavailable. Test restricted channels, repository collaborators and inherited document ACL changes before indexing private sources for product use. |
| A restricted path can affect a visible count, owner, conflict or citation | Authorize every supporting fact, edge and source version before evaluation. For a conflict, show only visible competing assertions. Compare outputs when hidden records alone differ. |
| A cached result outlives a grant or survives a restore | Install grants, denies, role membership and the tenant policy generation atomically. Restores require a new authority lineage. Recheck the release fence for history as well as current queries. |
| Temporal correction, expiry or incomplete sync | Pin valid and transaction time independently. A missing certification yields insufficient data. Test future-effective boundaries without writes, late corrections and a source gap spanning an empty result. |
| Model inference overlaps a policy change | Authorize model input, release the database lock during inference, then revalidate the full data, coverage, policy and temporal fence immediately before final output. Buffer generation until that check. |
| A file, preview or thumbnail becomes a parallel access path | Require object and version permission for each original, derivative and byte-range request. Bind locators to the authorized version. Expire retained copies under the deletion policy. |
| Instructions embedded in evidence cause external writes | Keep tool proposals inert. Bind a human approval to a normalized action, arguments, tenant, connector, expiry and idempotency key. Revalidate authority at execution and record the final disposition. |

## Shared decisions for review

| Draft items | Proposed integration contract |
| --- | --- |
| O-1 through O-5 | Version the template registry and source mappings. Arnold persists tenant-qualified identities. Each fact and source version carries required resources. A resolver join requires a visible issue, resolution link, commit and attributed author. |
| O-6, O-15 | Preserve visible alternatives and their proof groups. Distinguish exact empty, insufficient coverage and unavailable authority. Keep policy diagnostics out of public results. |
| O-7, O-8, O-14 | Keep policy, data, coverage and mapping stamps distinct. Eligibility also requires temporal compatibility. Keep hidden expiry boundaries internal. |
| O-9 through O-12, O-16 | Meter complete derivations. Guard empty results and join frontiers. Match old and new images, including deletes. Bypass admission when the complete evidence cannot fit. |
| O-13, O-21 | Arnold owns one storage transaction. A1 accepts its pinned read view. A3 seals at a defined linearization point. A replacement must fence against intervening data and policy writes. |
| O-17 through O-20, O-22 | Keep independent ACL/oracle logic and versioned shared fixtures. Pin baseline, adapter, shared type and mapping revisions for every comparison. Record team decisions separately from proposals. |
| O-23, O-24 | Scope role membership and resource rules by tenant. Deny overrides grant. Authorize historical requests under current policy. Preserve observed versus effective evidence and abstain when effective time is unknown. |

## Local implementation and evidence limits

The resolver accepts a trusted principal, typed query, explicit bitemporal point and optionally a pinned workflow mapping. A tenant authority supplies complete snapshot and policy replacements through compare-and-replace operations. Every successful replacement clears the single-entry cache. Exact results are serialized while the same process lock excludes updates. This permits conservative reuse at a fixed point and avoids dependence on a partial invalidation index. Losing policy authority withdraws release. Membership in the local role table and direct resource decisions come from trusted inputs. Provider synchronization, NOW/LATEST requests, durable invalidation, shared-worker ordering and model-output revalidation still require integration. The compact public projection deduplicates citations per row. Claim-level proof grouping and media locators need a separate approved public schema.

The product application's legacy global search route was unmounted after checking repository consumers. Existing semantic search uses organization and connector filters. Graph retrieval still scopes some reads by repository name. Neither path certifies source ACLs for enterprise data. The existing bearer verification consults persisted user status and role permissions. Startup seeds demo accounts and grants, and the configuration contains a development signing fallback. These are outstanding deployment issues.

Keycloak can provide OIDC discovery, code exchange and realm signing keys. A proposed enterprise adapter would validate issuer, audience, expiry and signature, bind the verified issuer and subject to a local tenant membership, then call the same resource policy as local login. Source ACLs and revocation remain AEKOS responsibilities. No identity migration or live realm was tested. [Keycloak OIDC endpoints](https://www.keycloak.org/securing-apps/oidc-layers)

## Integration sequence and acceptance

1. Arnold and Antony agree on policy lineage, CAS semantics, provider identity mapping and coverage-loss notifications. Alen supplies independent oracle decisions on the same checkpoints. Exercise revocation during release, restore and multiple workers.
2. Add the FastAPI adapter for trusted principals and certified data, then test search, chat, graph and file delivery against the same two-tenant fixture. Record all effective policy and data generations internally.
3. Attach original versions and locators to authorized claims. Verify PDF page coordinates, code lines, cells, slide regions and timestamp ranges against known fixtures. Implement upload and authenticated playback, then exercise removal of access between answer and preview. Stream only material authorized for that release.
4. Use Arnold's temporal graph read contract for graph comparison, change impact and incident timelines. A hidden edge must not alter the visible explanation, layout counts or path.
5. With Abhishikth, test proposed, approved, expired, revoked and duplicate tool operations against a harmless connector double. Record scope, approver and execution result without retaining credentials or private evidence.
6. Add tenant-scoped coverage, connector health, stale evidence, retrieval latency, model usage and research comparison views. Obtain infrastructure metrics from existing observability. Verify bounded retention and deletion across source copies, previews, indexes and retained answers.
7. Rehearse the issue-count demonstration with new matching facts, revoke/regrant, expiry and a missing-source case. Validate production authentication, backup restore and tenant separation on the actual deployment. Record configuration and results by lane.

## Questions for the team

- Which adapter certifies provider ACL completeness and publishes loss of coverage before readers can reuse an older view?
- Can the store atomically fence policy generation, membership, snapshot identity and evidence publication across all serving workers? How does restoration change the lineage?
- Which public locator identifies an immutable original and preserves alternative proof groups without disclosing hidden paths?
- Can Alen provide independent expected outputs for a role grant overridden by a direct deny, a revoked source on an otherwise visible join and a correction known after the requested transaction time?

## Message draft for Alen

I reviewed r2 against TIDE v1.0 and the standalone evaluator. I support tenant-scoped principals, deny precedence and current-policy checks for historical reads. For O-3 and O-23, I propose explicit resource bindings for each fact and source version, with source ACL coverage tracked per connector. For O-13 and O-21, Arnold should own the transaction and A3 should seal against the same policy and data view. Could we agree on the coverage-loss and restore semantics with Arnold, and compare your independent oracle on revoke, hidden-intermediate and exact-empty cases before wiring private source data into the application?

## Existing-work audit at 69716da

| Responsibility and requirement | Implementation and baseline evidence | Initial assessment and action |
| --- | --- | --- |
| Current tenant resource ACL, deny precedence, direct and role grants | tide/policy.py TenantPolicy.allows and tests/test_secure_resolver.py under tide-research | COMPLETE AND VERIFIED for the explicit read-rule model. PARTIALLY COMPLETE for enterprise authorization. No certified connector membership or inherited provider ACL ingestion. Require effective resource bindings from each source. |
| Snapshot and policy replacement, historical current-policy check | tide/resolver.py EvidenceResolver.replace_policy, replace_snapshots and resolve. Existing CAS, cache and writer tests | COMPLETE AND VERIFIED for one live authority and fixed selectors. PARTIALLY COMPLETE for R8. Supply per-request pinned ports and fence all replacements. |
| A3 and complete witness handoff | tide/evaluator.py evaluate and tide/issue_evaluator.py preserve native witnesses; tide/security.py seal flattens citations; resolver caches public bytes | PARTIALLY COMPLETE. Supply internal native result at a defined fence. Durable guarded installation, NOW expiry and independent correctness depend on A1/A2 and store acceptance. |
| Tool and result authorization | bedaa51 agent_runtime/runtime.py Runtime._attempt, _evidence_policy and _finish; intelligence/entry.py execute uses Ports | PARTIALLY COMPLETE. R6 checks descriptors, arguments, scope, retries and evidence. Connect Antony’s epoch and fact/provenance decisions. The final callback is internal only. |
| Knowledge API | backend/main.py removed router at 69716da; backend/tests/test_knowledge_boundary.py expects 404; backend/api/knowledge.py still defines the unsafe handler | PARTIALLY COMPLETE. Remove dormant exposure without publishing a new endpoint. |
| Other retrieval APIs | backend/api/search.py knowledge_scope, chat.py and graph.py read_graph. API tests exercise Phase 1 behavior | PARTIALLY COMPLETE. Connector RBAC and repository identity alone cannot certify per-object rights. Need provider ACL sync, tenant-qualified graph identities and certified vector candidates for private data. |
| Certified store, independent oracle, multimodal provenance and AT01 | tests/at01_harness.py, four external lanes. Cached 400274f and 01c79be have no Phase 2 store/oracle | BLOCKED for live integration. Exercise available fixtures separately. |
| Architecture decisions and handoffs | Alen r2 at 01c79be, existing review above, R8 at bedaa51 | PARTIALLY COMPLETE. Review individual items and distinguish proposals from shared decisions. |

Paths beginning with tide/ and tests/ in this matrix are relative to tide-research/. The baseline research suite passed 115 tests and skipped the four external AT01 lanes. R8 describes an older inventory of Antony’s work. Commit 69716da supersedes that inventory for the local policy and resolver.
