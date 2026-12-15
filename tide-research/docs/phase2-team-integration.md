# Phase 2 team integration

13 December 2026 · phase-2-integration · internal controlled verification

**Fresh strict AT01 passes on all five lanes. Formal AT01 and M1 remain open. Production exposure and A4 are no-go.** The shared decisions and template registry are [ready for review](team-contracts-v1.md). This report supersedes prior availability statements for these commits only.

## Source and decision log

The original single worktree was clean on abhishikth-phase-2. No staged or untracked work, tags or integration branch were found. A fresh fetch confirmed the published heads. The abbreviated Alen SHA in the handoff was missing its final character.

| Branch | Input SHA | Integration |
|---|---|---|
| main | 8bf84f9d887808e2a3824e33fcc71ffb70ecd69b | Immutable Phase 1 reference. Backend, frontend and Docker matched at R8. The integrated backend intentionally differs by global route retirement and tests. |
| abhishikth-phase-2 | bedaa516ccafba82da81fdf4261acfa72d186566 | Published R8 base. Retain evaluator, runtime, fixtures and prior artifacts. |
| phase-2-arnold | 9d3e921956c4cf7e312c023a16b69b6b0367eb8e | Direct descendant, fast-forward. SQLite migrations, maintenance, connectors, graph and tests. Reuse his AT01 reader, close WAL anchor before per-case cleanup. |
| feature/alen-independent-tide-oracle | 0fb7b3639266b5b2404ed688f25456f6df7521b7 | Merge independent tree unchanged. Identical specification blobs. Draft remains a draft. |
| antony-phase-2 | b6cd7b6d61143f84449db4b8113ee5948ffcc766 | Merge pinned security implementation. Shared files matched except two add/add conflicts. Keep B0 resource traversal unchanged by placing the resource-set helper with resolver. Extract the conformance test's acquisition function as a reusable strict policy adapter. |

No PostgreSQL dependency was introduced. Test-only adapter imports use the tests path. The two benchmark suites both supply test_benchmark.py, causing one initial collection error. The runner uses importlib collection and a separate oracle process. The CI job runs the strict core and independent suite. Local --all adds R2–R8. CI execution on GitHub has not been verified.

### Authority

The [master v2.0 §§1.1, 16–17](../../docs/phase%202/AEKOS_Phase2_Master_Technical_Specification_v2.0.docx) governs product gates. [TIDE v1.0 §§6–8, 10, 13](../../docs/phase%202/TIDE_Technical_Research_Specification_v1.0.docx) governs exact semantics, A1–A4 and baselines. The [r2 draft](../../docs/phase%202/TIDE_Architecture_Decisions_DRAFT.md), [reconciliation](tide-architecture-review-r2.md), [response](tide-architecture-response-to-alen-r2.md), [contracts](tide-shared-contracts-proposed-v1.md), [transaction proposal](m1-5-transaction-and-policy.md) and [storage proposal](../../docs/phase%202/TIDE_Storage_Transaction_Proposal_Arnold_r1.md) are design inputs. See [decision register](m1-semantic-decisions.md), [approval register](m1-5-approval-register.md), [acceptance checklist](m1-acceptance.md), [AT01 packet](m1-5-at01-readiness.md), [ledger](ledger-store-m1.md), [Arnold M2](phase2-arnold-m2.md), [Antony handoff](../../docs/phase2-security-review.md) and [Alen D1–D3](../../tide-oracle/README.md). These records establish implementation and research scope, with no new joint approval.

The [research archive](research/) covers R1 A4 formulation, R2 adaptive planning, R3 benchmarks, R4 inference, R5 multimodal verification, R6 bounded execution, R7 workflows and R8 orchestration. Those experiments overlap multiple official milestones. Master M1 includes a document pilot and locators beyond TIDE's fresh core. Master M2 includes guarded maintenance and A4. Neither a branch name nor R8 completion closes either gate.

## Acceptance matrix

| Requirement and authority | Evidence on this branch | Disposition and owner |
|---|---|---|
| TIDE M1, §§6–7, four bound evaluators, typed temporal models, hand labels and properties | B0 and M1 tests, unchanged frozen fixture files, replay and independent labels | Passed for research, Abhishikth |
| Master M1 temporal store, TIDE §6.1 | SqliteSnapshotReader and SqliteIssueSnapshotReader, restore/reopen, lineage, committed head, mapping and coverage tests | Passed on controlled partitions. Arnold must close VT certification gap |
| Master M1 authorization, TIDE §6.2 | TenantPolicy and PinnedRead, direct and role rules, deny precedence, provenance, current policy for history and revoked alternatives | Passed locally. Antony must certify live ACL completeness and recovery lineage |
| Master M1 oracle, TIDE §10 | Isolated D3 parser, temporal, ACL, grouping, witnesses, guard mutations, import independence tests | Passed frozen corpus. P-14 split below, Alen and team |
| Master §16 AT01/R01 mutations | All five fresh lanes, 63 original and 31 replay comparisons per lane. Inserts, deletion, moves, newly nonempty scopes, joins, future boundary, corrections, grants and revocations | Passed fresh checkpoints. All four must review scope |
| AT01 no stale exact hits, TIDE §§8, 10 | A2 randomized membership reuse against fresh B0, fence, gap, rollback, guard race and resolver cache tests | Partial. No all-template production A1 → A2 → A3 cache replay against independent oracle. Alen, Arnold, Antony |
| Master M1 ingestion pilot and source locators | R5 typed fixture locators, no D4 extraction delivery at selected head | Blocked, Alen |
| M1 mapping and approval register | Synthetic Jira/GitHub mappings only. Effective obligations and templates described in registry | Blocked, source owners and all four |
| M1 regression, complexity, baseline and deployment safety | [Complexity](m1-exact-evaluator.md), regression runs below, preserved Git baseline, retired router | Research regression passed. Remaining product ACL and release work blocks exposure |

Each lane ran **94/94** with no skipped lane. They are repeated evaluations of the same 94 cases. Lanes are synthetic/synthetic, SQLite/synthetic, synthetic/pinned, SQLite/pinned and SQLite/pinned versus isolated D3. Inputs are normalized synthetic version images, ACL rules and coverage declarations. The policy adapter advances a new resolver to each packet epoch. This tests actual policy decisions and real persistence, without simulating a live ACL feed. No expected values enter the oracle. No separate Arnold-versus-D3 runner was present. His published 30-seed, 60-step A2 differential checks reusable entries against B0. Both that test and the real-provider oracle comparison run here.

**Known differential discrepancy.** On a separate versioned input with visible effective P and effective Q for one issue, both List and Count differ. B0 returns the P member and D3 abstains. This is a specification ambiguity, preserved as two explicit disagreement assertions. With an observed P, both abstain. Treating observations as effective membership would change M1.3-05. See [P-14, C-08, P-17 and C-09 decisions](team-contracts-v1.md). Neither evaluator nor the 94 expectations were adjusted.

## Internal execution and security

[Session](../tide/team.py) acquires Arnold's snapshot and fence together for each query, requiring a common physical checkpoint and tenant heads. It publishes the immutable views to one local resolver by generation CAS and checks current subject and epoch. Numeric equality requires a trusted common policy publisher. It cannot prove that separately bootstrapped authorities have equivalent ACL contents. Do not share this process resolver across independent restore lineages.

The R2 exact strategy uses Antony's PinnedExact and B0 under the resolver lock. Scope cannot silently remove otherwise authorized facts. After revocation the test reacquires a current pin and allowed scope and compares native results against worlds without the withdrawn sources. Two proofs become one then zero, with exact empty permitted only under known ACL and coverage. Unknown authority must withdraw the whole policy. The complete TenantPolicy interface interprets a missing grant as denial.

R8 runs through [execute](../intelligence/entry.py) with trusted controlled inputs. General TEAM mode stays disabled. R7 exact reads are rebound to SQLite views under the same task authority. Project and incident workflows use actual structured reads with synthetic document and diagram evidence. Research uses controlled documents. Impact uses the R7 directed dependency graph. Arnold's graph represents ownership, project, resolution and authorship, with no equivalent DEPENDS_ON source. Do not infer failure from reachability or verified remediation from closure. [ResolverSources](../tide/team_ranked.py) is an explicit R2 temporal route for historical resolver evidence. B0 admits complete authorized paths first. Personalized PageRank scores only their graph edges, retaining all witness dependencies. It cannot serve an exact count. There is no live enterprise lexical, vector, media or graph index enabled.

**Handoff guarantee.** R6 checks policy, permissions, scopes, cooperative cancellation and cumulative budgets. Recheck data and pin around handlers and at dispatch. Buffer all output including the report. Session.seal starts a SQLite IMMEDIATE transaction, compares lineage, tenant data and policy epochs, coverage and mapping generations, then checks the pinned authority under its process lock while writers are excluded. That check is the internal decision point, assuming one authority and coordinated updates. A change before it withholds the result. Changes after it cannot recall data. Gates also reject cancellation and elapsed wall budget after the check. SQLite waits and provider calls remain cooperative. Acquisition, snapshot publication and worker memory still need product limits.

This is an internal sealed decision over trusted objects. TIDE §8.3 also calls for serialized structured dispatch under lock. Antony's local byte projection deduplicates citations and omits full proof groups. It is unsuitable as an Explorer response. No public serialization, distributed ordering, streaming guarantee, timing non-interference or durable approval execution is asserted. Affected drafts must be discarded and reevaluated under a new authorized context. No automatic retry with a fresh budget.

The [team tests](../integration-tests/test_team.py) use real threads and events at seal, withdrawal during simulated inference, real pin changes, ledger policy skew, coverage loss and generation changes. Antony's tests pause retrieval and serialization. R8 tests cover verification, approval rechecks, counterevidence, argument validation, cancellation, model repairs and nested charges. The 12 earlier revocation controls are sequential. Real inference races and multi-worker revocation remain open. R6 reservations are ceilings, separate from actual token/call charges. The protocol repair consumed two mock calls, 60 input and 8 output tokens in one parent ledger. No model owns execution authority.

### Maintenance and A4 gate

Maintenance applies event, old/new matching, dirty state and outbox in one write transaction. Duplicate events, stale sequences, gaps, reconciliation, deletion, fault rollback, retry and recovery have tests. Install compares the read fence before replacing evidence and indexes atomically. [Additional tests](../tests/test_team_differential.py) interleave a writer during guard registration and before install. A late install is stale, a serialized subsequent insert dirties the empty entry. Do not feed raw low-level commits into a selectively reused cache. A3's process cache is separate from A2 storage.

| Prerequisite | Technical finding and next check |
|---|---|
| Approved semantics, oracle, registry and mappings | Research foundation present. Resolve P-14, P-17, approve shared contracts and source authority, extend neutral cases |
| Certified store, atomic install, changes and A2 | Implemented with controlled coverage. Require VT-qualified certificate and move/reconcile recovery tests |
| Complete evidence, guards, expiry | D3 reference only. Need independent production A1 and all-template guarded mutation and clock-boundary replay |
| A3, dependencies and release | Fixed-point pin and joint internal decision tested. Require shared generation lineage, cache-hit witness revalidation and atomic public bytes |
| Repair and bytes | Need actual lazy repair path, contention and bypass counters. A2 uses JSON length plus 64 per posting/witness, missing real retained index and replacement costs |
| Workload, admission inputs and evaluation | R1 design exists. Need matched traces, tenant quotas, held-out judgments, calibrated CPU, invalidation, hit lifetime, repair and byte measurements |

**Technical no-go.** [R1 accounting](research/a4-cost-model.md) remains applicable with actual successful hit savings and observed repair frequency. In 100 seeded steps, 42 changed entry-events occurred. Selective A2 invalidated 252 with 210 unnecessary, record-only missed 38, relation-wide invalidated 400 with 358 unnecessary. The two conservative approaches missed zero on this trace. This excludes policy, coverage and mapping changes. Wildcards shorten useful lifetime, increase misses and can increase rebuilds. Charge actual lazy rebuilds, fence retries, publication, rejection and outbox work once. Do not charge every dirty event as a rebuild. Approve A1, certify A2 and A3, replay independently, instrument bytes and repair, then request separate A4 authorization. No admission or eviction algorithm was added.

Future comparisons must freeze corpus, questions, ACLs, clocks, hardware, model digest, cold/warm split, budgets, evidence rubric and judgments across GraphRAG, fixed routes, adaptive with and without verification, workflows, fresh exact and later optimized exact. Compare only admissible tasks. Keep simulated costs separate from measured CPU and latency. No superiority claim.

## Application and infrastructure

The retired global route is absent from FastAPI and OpenAPI. Empty router and identical 404 tests cover unauthenticated, invalid bearer and alternate tenant headers with no documents, paths, citations or private errors. This closes that route alone. Existing chat/search, repository graph filters, demo credentials and signing defaults still need the [security review](../../docs/phase2-security-review.md) gates. No new public endpoints, credentials, write tools or production streaming. Existing frontend remains compatible with Phase 1.

Proposed authenticated request body is {query:{template,template_version,params},valid_at,known_epoch}. Server derives identity, policy, mapping and snapshot. Proposed exact response uses C-08 result rows or count plus evidence, with authorized opaque snapshot handle, valid_at, known_epoch, mapping revision and limitations. Each row contains witnesses as arrays of AND atoms with OR across paths. Expose only authorized fact/version, source/version and rechecked locator handles. Typed locators require page and bounds, sheet/row/column, diagram edge and endpoints, or start/end milliseconds and transcript revision. Reauthorize previews. Return a generic withheld failure with no trace or inaccessible counts. No UI should consume internal audit data.

Host observations were Windows 11 Home, Ryzen 7 3750H, eight logical CPUs, 7.44 GiB RAM with about 1.84 GiB free at one sample, GTX 1650 4 GiB driver 555.97, about 136 GiB free on D and 181 GiB on C. Python 3.12.14, Torch 2.14.0 CPU, transformers 5.17.0, sentence-transformers 5.7.0, httpx 0.28.1 and jsonschema 4.26.0. No Docker, Neo4j or Ollama CLI found on host PATH. No configured sandbox services. Neo4j projection tested via recording driver, SQL via local SQLite, Jira/GitHub/REST and webhook handling via controlled payloads. No live API or credential use.

Ollama was absent from checked standard program locations and model manifests, with no running process or environment override seen. Curl to loopback port 11434 failed immediately with exit 7 both inside and outside sandbox. The R4 provider probe reported timeout. A custom installation elsewhere is unconfirmed. Windows and driver meet [published prerequisites](https://docs.ollama.com/windows). With separate installation and download approval, use the official Windows installer (allow 4 GB plus models), verify loopback, then run the following only on the approved host.

~~~powershell
ollama --version
curl.exe --noproxy '*' http://127.0.0.1:11434/api/version
ollama pull qwen3:1.7b
ollama list
curl.exe --noproxy '*' http://127.0.0.1:11434/api/tags
~~~

If the desktop service is stopped, start it or use ollama serve on loopback. The [configured 1.7B model](https://ollama.com/library/qwen3:1.7b) is a 1.4 GB download. Allow additional runtime and KV memory, free several GiB first and test a single 2,048-token CPU context. Pin the returned digest and independently verify offline operation before attestation in a separate approved configuration. Live text, streaming, repair, generation metrics, model planning, cancellation, VLM and reranking remain unverified. Nothing installed or downloaded.

## Remaining handoff

| Owner | Defect or missing proof | Required action and acceptance | Blocks |
|---|---|---|---|
| Abhishikth | Two P-14 semantic disagreements, incomplete P-17 and C-08 | Lead review of registry and packet revision. Retain old labels and get independent agreement on new effective, observation and multi-failure cases | M1 and AT01 |
| Arnold | TT-only certificates, possible missing history between old and new project reconciliation | Certify VT and missing partitions. Replay missed move, old/new snapshots and gap recovery with no false exact answer | M1 and AT01 |
| Arnold and Antony | Separate epoch publishers and no durable public release boundary | Commit common authority lineage, synchronize restore and seal complete bytes. Race policy, correction, crash and dispatch across workers | Guarded AT01 and deployment |
| Antony | No certified live user-to-resource ACLs or derivative delivery, remaining application risks | Prove role/direct deny, outage, file access, search, graph, approval expiry and revocation with two tenants and equivalent hidden worlds | Production |
| Alen | Oracle v1 limitations and missing production guard handoff | Independently judge P-14/P-17, review C-09 and deliver separately approved A1. Validate every template including empty joins and future expiry | AT01 and M2 |
| Alen | No D4 authorized pilot at selected head | Deliver immutable derivative revision and locator fixtures. Verify navigation and revoked previews | Master M1 and AT03 |
| Arnold | No live projection or connector sandbox | Exercise outbox rebuild, retry, real pagination, webhook and permission reconciliation with authorized test services | Deployment and AT02 |
| Abhishikth | Model and comparison conditions missing | After separate host approval, pin runtime and test generation through R4/R8. Freeze matched trace and measure repair/bytes before A4 request | Research and A4 |

[Reproduction and measured results](team-verification.md) · [Registry and decisions](team-contracts-v1.md)
