# Integration decisions and template registry v1

Review copy for all four owners. No new approval has been received. [M1 decisions](m1-semantic-decisions.md) and the [approval register](m1-5-approval-register.md) delimit the accepted standalone semantics. [Shared contracts](tide-shared-contracts-proposed-v1.md) define the proposed field sets. This document records the integration choices and outstanding votes. It does not change template versions or historical labels.

## Registry

Use [bind_query](../tide/templates.py) as the only executable registry. Require exactly template, integer template_version 1 and params containing exactly the indicated string. Preserve opaque IDs, case and native qualifiers. Reject invalid shapes and unknown versions. Bind tenant and principal from trusted identity outside params. For issues use [EntityId](../tide/issue_model.py) tokens system:instance:kind:native with an extra repository before the native commit ID. For ownership, require a tenant-local unambiguous service ID and source-qualified ingestion mapping before combining connectors. The string alone cannot certify that property.

| Template v1 and parameter | Required certified partition and lifecycle | Exact projection and full support | Minimum logical guard proposal |
|---|---|---|---|
| service_owners(service_id) | All ownership versions for service, including removal and replacement. No workflow mapping. | One row per distinct owner with every active ownership fact as a separate proof | ownership.service_id plus records |
| open_high_priority(project_id) | Jira project or GitHub repository, matching ISSUE records plus undecidable unscoped and observed candidates from that instance. Include transitions, moves, reopen and deletion. Pin status and priority profile revision, digest and intervals. | Distinct issue tokens, OPEN and HIGH or CRITICAL. Every qualifying assertion is a one-atom proof. | All four membership guards below |
| count_open_high_priority(project_id) | Exactly the same certified universe, clocks, ACL and workflow mapping as List | Integer cardinality of List with identical rows in evidence, including alternatives | Same as List, including zero |
| issue_resolvers(issue_id) | Issue and resolves partitions by issue, complete commit_with_author and author relations or certified reachable joins. Require authoritative link and current episode, end at reopen or withdrawal. No membership mapping. | Distinct commit and primary-author pairs with every compatible issue, link, commit-author and author tuple. Closure attribution alone proves no fix effectiveness. | Issue and resolves by issue, conservative commit_with_author and author relation guards, including missing join partners |

Common requirements apply to every row. Use a committed UTC valid instant and known commit epoch, both half-open intervals, immutable physical lineage and watermark, current tenant policy even for history, source revision and all supporting resource decisions before contribution. No guessed effective dates. Duplicate deliveries of an identical version collapse. Preserve every alternative and every required source per atom. Depend on all fact versions, source changes, mapping identity, certificate generations, policy lineage and the next relevant temporal boundary. Status is exact (possibly empty), insufficient_data or unavailable. None may enter production materialization yet. Eventual eligibility requires complete C-09 through C-17 validation and whole-bundle capacity.

**Certification decision proposed for joint review.** Abhishikth maintains the registry, query and join requirements. Arnold attests ingestion, versions, lifecycle, temporal intervals, partition completeness, committed snapshots and dependencies. Antony attests principal binding, complete current ACL and dispatch. Alen checks expected answers, evidence and guard completeness independently. A certificate must bind tenant, source instances, template/version, partitions including join frontiers, covered VT interval, TT watermark, mapping and reconciliation state. A project certificate alone cannot prove ingestion of project-less facts. A populated table cannot prove absence. Unknown coverage blocks exactness. The present team tests use controlled scope claims. Production certification needs joint approval and source-owner sign-off.

## Contract matrix

All C identifiers below refer to proposed v1. Research means approved only within the M1 research scope. Integrated means executable here with controlled inputs. No row records new team approval.

| ID | Producer → consumer | Binding and actual implementation | Compatibility, evidence and decision |
|---|---|---|---|
| C-01 | Abhishikth → all | Registry above, templates.py | Research, adapter and four-template tests |
| C-02 | Arnold → B0, A3, Alen | Tenant, fact ID/version, qualified entities and immutable source/version plus required resources in model, store_codec | Integrated on fixtures. Native ownership identity agreement pending |
| C-03 | Source owners and Arnold → B0 | Scope, status, priority, revision and validity in WorkflowMapping | Research, mapping pin tests. Ratify Jira raw IDs, GitHub priority labels, authority for close/reopen, commit attribution and deletion per connector |
| C-04 | Arnold → readers | ReadView lineage, head, VT and TT, snapshot_and_fence | Integrated, concurrent ledger tests. Fixed points only |
| C-05 | Arnold → B0 | CoverageClaim by relation/key and TT, incomplete dominates | Integrated on certified fixtures. VT bounds and cross-partition reconciliation blocked |
| C-06 | Antony → B0 and runtime | Principal, role membership, direct and role rules, PinnedRead epoch and generation | Integrated, secure resolver and withdrawal tests. Live ACL freshness and shared lineage pending |
| C-07 | B0 → R8 and A1 | Status, row keys, evidence paths, count and source references | Research, strict matrix. P-14 and P-17 remain open |
| C-08 | Harness ↔ Alen | Neutral packets and result/context v1 | Integrated on frozen inputs. Extensions below require joint consent |
| C-09 | Alen A1 → Arnold A2 | Tenant plus LogicalGuard(relation,key_kind,key_value) | Proposed, D3 and A2 tests only. No production compiler |
| C-10 | A1 → A2 | Union of FactReference across all proofs plus non-record dependencies | EvidenceDraft accepts records. Production completeness unverified |
| C-11 | Connectors → Arnold | ChangeEvent tenant, ID, source, scope, sequence, operation, version images. Maintenance derives old/new images | Integrated synthetic replay, gap and rollback tests. Require every writer to use maintenance |
| C-12 | A1 → A3 | Time window and next boundary | Fixed points only. Latest/time expiry unimplemented here |
| C-13 | A1 → A2 and A3 | Canonical rows, witness slots, dependencies, guards and compile epoch | Storage implemented. Oracle draft is a reference. No production handoff |
| C-14 | A1 and A3 → store | Principal, scope, template/version, point, mapping and lineage | Resolver uses in-memory context key. Durable canonical key contract pending |
| C-15 | Runtime and storage → caller | Usage, calls, deadlines, evidence bytes and retained capacity | R6–R8 lease tests. A2 size estimate insufficient for A4 |
| C-16 | Arnold → installer | Tenant, lineage, data and policy epochs, coverage and mapping generations | Maintenance.install and concurrency tests. Joint writer protocol pending |
| C-17 | Antony and Arnold → R8 | Pinned generation plus ledger fence at buffered decision | Session.seal tested internally. Public bytes and distributed ordering blocked |
| Media v1 proposal | Alen → R5 and Explorer | Authorized source, revision, derivative lineage, typed locator, limitations | R5 controlled fixtures only. D4 and live delivery unverified |
| Failure v1 proposal | All → client | Binding code, internal status and sanitized response | P-17 below. Simultaneous failures need approval |

## P-14 decision record

[TIDE §6](../../docs/phase%202/TIDE_Technical_Research_Specification_v1.0.docx) requires effective validity and distinguishes observation time. It gives no OBSERVED-only membership rule and no explicit cross-project grouping rule. Effective evidence is supported by the general temporal rule and M1.3-04/05. The proposed OBSERVED-only rule would reverse current research behavior. A visible observation can cause uncertainty even outside the requested project. Its observed date cannot establish effective membership. A and B in [D3](../../tide-oracle/README.md) actually start with an **effective** member of P.

| Controlled List and Count input | B0 with SQLite and pinned ACL | Independent D3 |
|---|---|---|
| Effective P, no observation | Exact member | Same |
| Observed P alone, with effective Q, or with observed Q | insufficient_data | Same |
| Effective P and separate effective Q for same issue | Exact member (A) | insufficient_data (B) |
| Effective P and denied Q | Exact with only visible proof | Same |
| Two eligible effective P proofs | One member, both proofs | Same |

Recommendation pending all four votes is A for the existing effective-time research query, filtering by eligible source and scope before membership conflict detection. Preserve uncertainty for relevant unscoped or observed evidence. A hidden fact cannot contradict visible evidence. B would require a wider SQLite candidate read and B0 grouping. OBSERVED-only would require a separately versioned predicate, definitions of observation validity, missing evidence and moves, revised reader and independent labels. Do not overload lifecycle or resolver semantics. Keep the old suites and both interpretations. [Separate differential tests](../tests/test_team_differential.py) assert the disagreement explicitly. Moves, deletion, overlapping versions and retroactive history also run in the frozen, ledger, connector and maintenance suites.

## C-08 and failure decisions

[Packet v1](m1-5-at01-readiness.md) suffices for these 94 controls. The isolated process receives facts and replay images, trusted identity, query/source binding, requested clocks, committed head, logical checkpoint, coverage flag, mapping and direct policy inputs. It computes visibility, joins, grouping, status, counts and witnesses independently. Compare sets of row identities, sets of complete ordered-role paths per row, and all fact/source versions. Separately require wire ordering, exact count types and canonical context in the harness. List/Count evidence agrees. Validate physical snapshot and certificate on the B0 side. A logical label alone cannot authenticate a physical snapshot. For mapping digest use SHA-256 over UTF-8 of Python json.dumps with sorted keys, compact separators and default ASCII escaping, exactly the [manifest fields](../tide/issue_snapshot.py) including UTC ISO intervals, null open ends and transaction bounds. No traversal order is a semantic requirement.

Propose a new packet revision for role rules, unknown ACLs, multiple failures, signed partition identities, source mapping authority and restore lineage. Require separate Alen parser, adversarial judgments and all four approvals. Preserve v1.

| Failure class | Internal decision for integration |
|---|---|
| Malformed or unsupported query | invalid_query or unsupported at binding |
| Untrusted authority or tenant | Refuse admission before reads |
| Missing snapshot, future epoch, stale pin, mismatched snapshot ID, policy outage | Withhold. Unavailable where no reliable read exists. Resolver may report insufficient_data for an absent view |
| Missing relation, incomplete coverage, missing or inactive mapping | insufficient_data |
| Wrong active mapping identity or scope | unavailable |
| Unknown ACL coverage | Withdraw authority. A complete policy with no grant is a different case |
| Denied fact or provenance, hidden conflict | Exclude that proof before grouping. Exact empty only with complete coverage |
| Visible unresolved required predicate, conflicting eligible membership | insufficient_data unless excluded independently. Version integrity errors can return unavailable |
| Resource exhaustion | Stop, no truncated proof or approximate replacement |

No total order approved. Policy absence plus incomplete coverage returns unavailable at acquisition in the test. D3 prioritizes unavailable over insufficient_data. B0 can check coverage first. Keep internal diagnostics separate and collapse sensitive public errors to a generic withheld outcome. Antony and Alen should review P-17 with both other owners.

## C-09, installation and release decisions

Alen should supply a reviewed production A1 port taking bound query, certified snapshot, complete B0 answer and policy context and returning the full EvidenceDraft plus coverage, time and authorization dependencies or a refusal. Keep oracle code out of production. Arnold binds tenant outside LogicalGuard. Translate an oracle wildcard only under an approved vocabulary. For membership retain project_id=P for direct membership and moves, project_id=<unscoped> for uncertain membership, @time_basis=observed for observations regardless of project, and issue.* for unresolved counterclaims or uncertain scope. A complete relation wildcard subsumes the others but over-invalidates. The three selective keys alone miss B. A time-basis guard can overmatch other sources. Never use a guard match as authorization. Tenant and source remain evaluation boundaries.

Match old and new images, including deletes, moves, time changes, priority, status, corrections and provenance changes. Missing keys require broad invalidation. Unrecognized basis must fail validation. Guard even empty answers and absent joins. Mapping, coverage and policy use separate generations. Conservative invalidations may discard still-valid fixed history. Reuse at latest also requires clock-only expiry. The negative project-only test in test_maintenance_a2.py deliberately demonstrates a stale answer. Restrict evidence-bearing writers to atomic Maintenance operations. A raw Ledger.commit is not equivalent to A2. Require all four to ratify guard coverage, serialized installation and the release protocol in the [integration report](phase2-team-integration.md).
