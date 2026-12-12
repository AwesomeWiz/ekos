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

## Decision review against Alen r2

All rows remain draft. T references the research specification v1.0. M references the master specification v2.0. “Gate” identifies the earliest affected integration. The fixed-point adapter can run controlled fixtures while these decisions are pending.

| Item | Proposal or unresolved choice and reference | Responsibility | Antony’s position, implementation implication and acceptance test | Gate |
| --- | --- | --- | --- | --- |
| O-1 | Relation names, fields and join keys, T §6.1–2 | Dependency on Abhishikth | Conditional agreement with the R8 typed relations. Arnold must persist source-qualified join keys. Replay colliding native identifiers. | Store |
| O-2 | Open/high enum sets, T §6.2 | Dependency on Abhishikth | Bind each workflow mapping to scope, revision and digest. Compare list/count under changed mappings. | Store |
| O-3 | Resource assignment per relation, T §6.1–2 | Shared | Require the fact, intermediate relationship, source versions and extra resources. Arnold must certify completeness. Exercise each denied dependency independently. | Live ACL |
| O-4 | Template version IDs, T §6.3 | Dependency on Abhishikth | Pin the approved registry revision before durable reuse. Test incompatible bound query versions. | Durable reuse |
| O-5 | Resolver output as commits, authors or pairs, T §6.2 | Dependency on Abhishikth | Conditional agreement with R8 pairs and full alternative paths. Ask Alen to compare distinct pairs with multiple proofs. | Oracle |
| O-6 | Set versus conflict for owners, T §6.2, §11.1 | Shared | Retain all authorized alternatives with witnesses. Clarify conflict projection. Compare two visible owners with one hidden owner. | Public schema |
| O-7 | Bundle completeness and epoch fields, T §6.3, §11, M §5.1 | Shared | Separate policy, data and coverage stamps. Local generation conservatively covers all snapshot replacements. Test policy-only and coverage-only withdrawal. | Durable reuse |
| O-8 | Bundle state enum, same references as O-7 | Shared | Clarification needed on legal transitions and recovery. Reject unsupported state and replay interrupted installation. | Durable reuse |
| O-9 | Witness/cache budget, T §6.3, §8.1, §9 | Dependency on Alen and Abhishikth | Charge full witness alternatives and index bytes. Bypass admission if oversized. Test maximum join fanout. | Admission |
| O-10 | Interim admission before A4, T §8.4 | Outside Antony’s scope | The one-entry fixed-point cache is an existing local implementation. Compare bypass and bounded policies after team selection. | Admission |
| O-11 | Per-template guard key kinds, T §11 | Dependency on Alen | Require empty and join-frontier guards. Compare an insertion against an initially empty answer. | Guarded A3 |
| O-12 | Exact/wildcard and old/new/None matching, T §6.3, §8.2 | Dependency on Arnold and Alen | Broaden invalidation on incomplete images. Replay deletes and previously nonmatching records. | Guarded A3 |
| O-13 | Transaction ownership/nesting, T §8.1, §8.3 | Shared | Recommend one store-owned unit of work. A3 passes its read context to A1. Test a concurrent write between evaluation and publication. | Live A3 |
| O-14 | Expiry computation including restricted versions, T §8.1, M §4.2 | Shared | Conservative private boundaries must include future-effective matches. Compare outcomes before and at expiry and inspect public metadata. | NOW reuse |
| O-15 | Exact, insufficient and approximate status names, T §11.1, M §13 | Shared | Preserve B0 failures internally. Specify public translations with R8 before exposing results. Test exact empty versus missing coverage. | Public schema |
| O-16 | Deriving record dependencies, M §4.1, T §8.1 | Dependency on Alen and Arnold | Include every supporting fact and source version. Guards handle new matches. Test alternate proof invalidation. | Guarded A3 |
| O-17 | Shared oracle/B0 fixture input, ADR-01 | Dependency on Alen | Conditional agreement with neutral AT01 packets. Oracle must compute independent judgments. Compare all four templates and replay. | AT01 |
| O-18 | Recording TIDE revision in AEKOS, M §17.2 | Shared | Pin research and adapter commits separately in deployment manifests. Reproduce from a clean checkout. | Deployment |
| O-19 | Candidate Phase 1 baseline 3273f1d, M §2.2, PD-4 | Shared | Clarification needed. R8 uses 8bf84f9 as a control. Compare trees and record the team’s chosen baseline before performance claims. | Evaluation |
| O-20 | Specification directory and Markdown copy, M §19.3, PD-3 | Shared | Continue referencing the versioned originals under docs/phase 2. Review cross-links if relocated. | Documentation |
| O-21 | Atomic store installation, T §8.1, §11, M §17.1 | Dependency on Arnold and Alen | Require conditional publication of complete bundles and indexes. Reject on intervening changes. Test rollback and restore lineage. | Guarded A3 |
| O-22 | Shared type names, defining modules and version, M §17.1, T §14.1 | Shared | Current adapter imports R8’s actual types. Pin both revisions and run the overlay contract suite when either changes. | Cross-branch integration |
| O-23 | Principal-to-role membership, T §6.2, §11, M §5.1 | Antony-owned | Recommend tenant-local trusted membership with explicit denies overriding direct and role grants. Replace memberships and rules in one epoch. Explicit inherited effective rights require a certified source mapping. Test role withdrawal during handoff. | Live ACL |
| O-24 | Observed-time representation, T §6.1 | Dependency on Abhishikth and Arnold | Preserve time basis and abstain on unsupported historical claims. Verify effective and observed variants against oracle judgments. | Historical store |

## Integration contracts and verification

T §8.3 specifies a clean, time-compatible bundle with complete coverage, a current policy epoch and authorized witnesses. Otherwise A3 compiles afresh in the same transaction and seals at the current snapshot. Equivalence is to Eval(q, D_authorized(t,s,p)). I1–I7 also depend on guard coverage, atomic mutation and invalidation, and abstention. The native adapter uses the permitted fresh fixed-transaction path. It evaluates B0 under the resolver lock and returns the native result including every alternative, dependency, count witness, temporal point and mapping. The legacy byte-returning method remains the compact citation projection. Guarded A3, NOW/LATEST and durable recovery require the shared store and compiler.

| Source under tide-research/ | Interface | Guarantee |
| --- | --- | --- |
| tide/resolver.py | EvidenceResolver.pin(principal) → PinnedRead | One trusted principal, live resolver instance, policy epoch and snapshot generation. Missing authority or wrong tenant raises ReadUnavailable. |
| tide/resolver.py | PinnedRead.epoch(context), authorize(context, resources, facts, *, scope=None), fence(task) | Under one process lock, check current policy, fixed generation and fact-version bindings including each provenance resource. Unknown fact denies. Stale context raises ReadUnavailable during authorization. |
| tide/resolver.py | PinnedRead.exact(query, point, snapshot_id, mapping=None, *, scope=None) | Certified fixed-point B0 result or typed failure. Scope and ACLs constrain inputs before joins and counts. Caller must recheck before later handoffs. |
| tide/r8.py | workflow_ports(pin, task, *, approvals=None), PinnedExact(pin, allocation) | R8 Ports and fresh planner strategy. Trusted task supplies descriptor rights. The fence binds workflow ID, agent, principal and scope. Runtime checks read effect, arguments, descriptor rights, budgets and output dependencies. |

Generation covers replacement of the complete trusted snapshot set, including missing coverage. Reusing a pin after any replacement fails conservatively. A restart creates a new authority instance. Credential verification, provider ACL freshness, tool-right assignment and immutable media locator certification remain upstream responsibilities. Derived evidence with unknown fact dependencies is withheld. Every permission decision is a scan over tenant rules per resource; building the fact binding index is linear in fact/resource occurrences. The single-process lock orders policy updates with exact evaluation and byte serialization. R8 checks before and after trusted handlers. A check followed by a provider call or network write is not an atomic external release. A policy change may overlap an admitted read; later evidence is withheld on revalidation. Worker isolation and transport handoff need separate tests on the deployment.

### Reproduction

Run the research tests from tide-research with the repository environment. To exercise the R8 contracts without merging either branch, export the pinned research tree to an empty temporary directory, then overlay only the paths below. The five added integration tests use fixture ACLs and snapshots. They exercise the real planner, scheduler, handoff and all four native result types.

```sh
root=$(pwd)
stage=$(mktemp -d)
git archive bedaa51 tide-research | tar -x -C "$stage"
for module in resolver policy security validation visibility r8; do
  cp "tide-research/tide/$module.py" "$stage/tide-research/tide/"
done
cp tide-research/integration-tests/test_antony_r8.py "$stage/tide-research/integration-tests/"
(cd "$stage/tide-research" && "$root/.venv/bin/python" -m pytest -q integration-tests/test_antony_r8.py)
(cd tide-research && ../.venv/bin/python -m pytest -q -rs)
```

| Verification on macOS arm64, CPython 3.14 | Actual outcome |
| --- | --- |
| Research baseline and final | 115 passed / 4 skipped before edits. 120 passed / 4 skipped after edits. The new AT01 conformance test compares the pinned read policy on 94 synthetic checkpoints. |
| Backend baseline and final | 167 passed then 168 passed. Used isolated exports, temporary SQLite and the suite’s TestClient, Chroma and embedding fixtures. Two dependency deprecation warnings. The removed handler has no routes even when imported. |
| R8 integration-tests, enterprise-tests plus benchmarks/enterprise/tests, agent-tests plus benchmarks/agents/tests, reasoning-tests plus benchmarks/evidence_support/tests | 47, 66, 60 and 66 passed respectively. The 47 includes 42 upstream cases and five Antony integration cases. Ranked, comparative, multimodal and four workflows used R8’s fixture providers. Only the five new tests used Antony’s ports. |
| R8 model-tests, benchmarks/adaptive/tests, planner-tests, tests | 230 passed, 6 skipped. Two opt-in live model probes and four external AT01 lanes were unconfigured. These suites overlap the local research coverage. |
| Environment failures during setup | A combined benchmark collection encountered duplicate module names. Separate suite commands resolved it. Four manifest tests required Git metadata in the export. Re-running at the pinned Git revision resolved all four. |
| Service-backed AT01 and M1 | Open. Arnold’s certified store/graph, shared transaction fence, live provider ACLs and Alen’s independent oracle/authorized media inputs were unavailable on the reviewed branches. |

Timing sample at implementation tree d1d8421 on Darwin arm64, one synthetic ownership fact and three resource grants, no contention. Median of five timeit.repeat batches of 10,000 calls was 0.74 µs for pin, 1.77 µs for a fact permission check, 5.26 µs for native exact evaluation and 1.35 µs for cached public resolve. Reproduce with PYTHONPATH=.:tests from tide-research, using setup() and QUERY from test_secure_resolver and timeit.repeat(number=10000, repeat=5). These timings describe local functions. Database, provider, model and network costs need live measurements.

### Team handoff

**Abhishikth** — Bind a trusted task to workflow_ports and supply PinnedExact to the existing Planner. Four native fixture outputs including alternative resolver paths matched your result types. Concurrent withdrawal withheld the whole result. Your current TEAM mode is still disabled. Keep the engine internal until shared release certification.

**Arnold** — Please supply the tenant-qualified fact-to-resource bindings, immutable snapshot and coverage identity, authority lineage and atomic version fence. We can replay corrections, coverage loss and revocation at the same handoff checkpoints. Local CAS and lock tests do not establish multiworker ordering.

**Alen** — Please review O-3/O-6/O-13/O-15/O-23, then run the independent oracle on the 94 neutral AT01 checkpoints. We need immutable authorized locator and counterevidence fixtures and a recorded decision on the visible conflict schema. The r2 positions remain proposals.
