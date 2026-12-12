# R7 enterprise intelligence workflows

R7 implements a read-only engineering impact workflow and three smaller workflow templates using R6 execution. The versioned registry binds trusted caller inputs and permissions to deterministic plans. Each registered tool runs through R6 validation, current-policy checks and cumulative resource limits. R2 provides fixture retrieval and fresh exact evaluation, R5 verifies claims and validates reports, and R4 supplies the existing cancellation and structured-output boundary. R7 exercises deterministic templates. A request for local model planning fails with a missing capability in this configuration.

The implementation follows the Phase 2 master specification's authorization of facts, intermediate graph edges, tools and reports, and the TIDE specification's requirement for revalidation after inference and before dispatch. The R6 dependency demonstration established a path between known endpoints. R7 first discovers bounded reachable components, then proves the selected paths. The R6 project demonstration supplied the exact-to-table-to-report pattern. R7 extends it to four exact bindings with List/Count witness reconciliation. [Phase 2 master specification](../../../docs/phase%202/AEKOS_Phase2_Master_Technical_Specification_v2.0.docx) · [TIDE research specification](../../../docs/phase%202/TIDE_Technical_Research_Specification_v1.0.docx) · [R6 architecture](bounded-agent-runtime-r6.md)

## Engineering impact analysis

The stored relationship points from **dependent → dependency**. For a change to a library, reverse traversal starts at the library and discovers dependents. Forward traversal answers what a component depends on. A query selects one explicit dependency type, either `depends_on` or `builds_with`. Documentation links are outside both traversals. The output distinguishes one-hop and multi-hop paths. Downstream reachability indicates **potential impact**. Observed incident symptoms and source-attributed explanations are separate verified findings. These fixtures have no evidence confirming future failure, and the workflow assigns no score or business severity.

The graph provider is a bounded synthetic snapshot pinned to a tenant, principal, policy epoch, certified source scope, physical snapshot ID, valid instant, known transaction epoch, committed watermark and mapping identity. Node and relationship versions reuse TIDE's half-open effective and transaction intervals. The same effective instant at two transaction epochs can select different versions after a correction. The algorithm rejects incompatible snapshots and concurrent visible versions of a relationship. Relationship artifacts retain the actual relationship ID, source revision and locator, and hold the endpoint and relationship provenance required by R6 policy checks. Supplementary architecture and incident documents occupy separate evidence lanes.

1. Admit eligible nodes in the pinned tenant and view. For each candidate relationship, require both endpoints, the selected temporal version and type, and current permission for the fact and every required source. Exclude denied edges or endpoints before building adjacency. Propagate an unknown policy decision as a safe failure. The fixture input has separate ingestion bounds of 128 candidate nodes and 256 candidate relationships.
2. Build authorized adjacency in the requested direction. Use breadth-first search with a visited set and a stable tie-break of destination canonical ID and relationship ID. Keep the first predecessor for each discovered node. The default traversal limits are depth 5, 17 visited nodes including the root, 128 examined authorized edges, and 16 paths. The supported maximum depth is 8. Search checks cancellation and the R6 deadline while filtering and traversing.
3. Send the selected predecessor forest to R5 as typed native relationship artifacts. R5 proves the path to or from each reachable endpoint and returns the ordered citations. Traversal results list one shortest authorized path per component. They need no enumeration of every cycle or alternate path. Output order is by distance, then canonical path identity.
4. Join optional enrichment only to supported reachable components. Ownership comes from the native `service_owners` result for the canonical service ID. An issue must appear in the exact project's `open_high_priority` membership and have a separately verified service-to-issue association. Unresolved owner coverage remains explicit. A source-attributed historical incident or design decision can accompany a path without converting potential impact into a prediction.

The R6 plan is acyclic even when the data graph contains cycles. The shortest-path argument follows from processing all nodes at depth d before those at d + 1. Every admitted predecessor connects a previously visited node to a newly visited one. Since every traversed edge and endpoint was authorized in the same pinned view, concatenation preserves that authorization condition. No sufficiency argument depends on a denied node. Consider path validity, source coverage and policy validity separately at handoff.

### Coverage and cost

The returned set is exhaustive **within the certified authorized fixture view** only if the provider certifies coverage, the traversal frontiers are exhausted within budget, and the selected paths verify. This certificate covers neither all enterprise sources nor all path permutations. The report marks missing certification and depth, node, edge and path limits explicitly. A complete graph scan can accompany a partial investigation when ownership is missing or authorized documents disagree. A caller requiring complete findings receives abstention when verification cannot establish the requested coverage. Exact subresults remain attached to permitted partial responses. An invalidated or inconsistent snapshot withholds the whole result.

Let N and M be candidate nodes and edges, A admitted edges, Δ maximum admitted fanout, V and E the visited nodes and examined authorized edges, P emitted paths and D maximum depth. The fixture projection scans O(N + M) candidates, plus policy processing for referenced fact and provenance sets. Stable adjacency sorting costs O(A log(Δ + 1)). Breadth-first search costs O(V + E), and path output and citation construction require up to O(PD) space. R5 independently verifies each path over the predecessor artifacts, including its own adjacency construction, sorting, fusion and citation checks. A conservative bound for the path checks after projection is O(P(V + A log(Δ + 1))), separate from the context-selection overhead for all evidence. Local fixture retrieval and exact evaluation add their own costs. Resolver joins can emit a product of complete witness alternatives. R7 preserves those witnesses, and the R6 evidence lease can reject an over-budget result instead of truncating it. R6 scheduling remains O(L + S log(S + 1)) for S plan steps and L dependency edges, separate from data-graph work.

## Secondary workflows and reports

| Workflow | Implemented composition and output |
| --- | --- |
| Incident investigation | Read timeline, dependency diagram, earlier retrospective and mandatory counterevidence through R2. R5 separates recorded symptoms, temporal ordering, contradictory candidate causes, verified causes and verified fix effectiveness. Fresh `issue_resolvers` supplies source-attributed commit/author witnesses. The contradictory and unanswered claims remain in the report context. A closure alone supplies no fix-effectiveness evidence. |
| Enterprise research | Bound the decomposition to typed R5 claims. Verify a first acquisition before taking the optional follow-up. Known counterevidence belongs to mandatory batches. Compare recorded before/after quantities from authorized archival reports at one pinned investigation snapshot. R5 rejects a copied report as an independent corroboration source. Single-read and fixed multi-read variants use the same final verifier. |
| Project intelligence | Read `service_owners`, `open_high_priority`, `count_open_high_priority` and `issue_resolvers` with their actual scopes. Compare List and Count membership including every witness, physical snapshot and mapping. Use R5 to verify the deterministic counts, known dependency and a documented risk. Render verified findings in a table and bind a bar-chart specification to the verified quantities. The underlying exact results remain attached. |

The structured summary contains the verified response, contradiction and unanswered findings, an optional R5-validated report, and advisory actions tied to the unresolved claim IDs. Advisories ask for missing evidence or reconciliation of contradictions. The formatter reads only the result admitted by R6 and invokes no tools. All results remain internal. The project fixture covers the existing open high-priority template and authorized issue associations. It supplies no general all-open query, productivity metric or inferred trend.

## Policy and the A3 handoff

The existing authorization port controls policy. R7 supplies typed predicates, scope and provenance requirements. R6 checks current authority again before tools, evidence combination and internal result handoff. Known authorized counterevidence remains available to verification when omitted from a draft. If scope changes, the prototype invalidates affected output rather than keeping conclusions with fewer citations. The fixtures model deny precedence through their allowed views. They implement no production policy resolver.

The shared revocation fixture exercises fresh B0 resolver evaluation through R6. The same canonical commit–author pair initially has two complete witnesses, with independently readable author-link sources. Under a new pin with certified coverage, one revoke yields one whole witness and two revokes yield the same visible empty exact result as the no-link control. Unknown ACL coverage is modeled by withholding the fixture's certification of covered relations. It abstains. Policy outages, epoch changes before invocation, inside a mock inference callback and before release, and repeated changes withhold payloads and prior exact inputs. A changed data stamp at simulated release withholds output, and a separately rebound fresh request uses the new view. The mock callback consumes no live-model inference. Audit tests inspect trace and checkpoint metadata for hidden identities.

R7 cannot certify concurrent revocation safety or release bytes to a consumer. The local fixtures have no authenticated seal, atomic check-and-release, production fence, or constant-time timing guarantee. Scoped coverage certification, authenticated read views and production-safe outward statuses still require the team contracts. The reviewed local refs contain Alen's r2 design at `01c79be` and the prior Arnold/backend and Phase 1 ingestion branches. No compatible production adapters are present in those refs. [C-06 and C-17 boundary](../tide-shared-contracts-proposed-v1.md) · [Authorization and transaction proposal](../m1-5-transaction-and-policy.md) · [AT01 lanes](../m1-5-at01-readiness.md)

## Benchmark and findings

`aekos-enterprise-workflows-v1` has 49 fixtures across six development, 31 held-out and 12 security cases. Tests use separate authored outcomes for component sets, paths, citations, classifications, source counterevidence, required claims, complete exact witnesses and terminal states. “Held-out” denotes a separate fixture family. All judgments are provisional and share the same project authorship; there is no external review.

| Measure | Result |
| --- | --- |
| Fixture task and terminal label matches | 49/49 |
| Authorized reachable component sets | 24/24 released graph cases |
| Verified paths and supporting path citations | 26/26 paths, 31/31 citations |
| Required claim coverage | 85/97. The 12 unanswered claims remain explicit in partial investigations. |
| Counterevidence and released unsupported causal claims | Four contradiction citations retained across architecture and incident cases. Zero unsupported causal findings in the controlled comparison. |
| Duplicate evidence | One repeated source segment suppressed and zero retained duplicates. |
| Terminal outcomes | 24 complete, 10 partial, 12 failed, 1 abstained, 1 cancelled, 1 budget exhausted |
| Resource and security observations | 95 tool calls, 60 charged retrievals, 0 model invocations, 0 observed scope or budget violations. Budget exhaustion is an expected controlled case. |

The persisted run recorded about 88 ms wall time and 63 ms process CPU across the 49 fixtures. This measures template compilation, the R6 scheduler, local retrieval and verification together. Scheduler-only overhead and production latency were outside this measurement. The fixture graph uses a fixed CPU estimate per read. R2 reports its estimates separately from the host clock. The JSON stores profile limits, sanitized outcome counts, source hashes and comparative controls. [R7 fixture results](../../benchmarks/enterprise/results/r7-fixtures.json) · [Hand-authored labels](../../benchmarks/enterprise/labels_v1.py)

| Hypothesis | Controlled observation and limit |
| --- | --- |
| H1. Transitive reachability | The transitive, diamond and cyclic cases produced 7 relevant paths across the three queries versus 4 with direct-only analysis. Both used two R6 calls per query. The direct-only variant remained partial under the same closure requirement. This is a path coverage result on fixtures. |
| H2. Conditional retrieval | On the redundant research follow-up, conditional and fixed returned the same verified change. Conditional made 1 retrieval versus 2. When a follow-up was necessary, conditional and fixed both made 2 retrievals and the conditional variant added one verification call. The single-read variant abstained on this required follow-up. |
| H3. Claim verification | A deliberately seeded offline draft had 2 unsupported causal assertions out of 3 assertions. The verified incident result released neither and retained contradictory candidate causes and unanswered questions. The unchecked draft was never sent through a workflow or released. |
| H4. Coverage semantics | Five truncated or uncertified graph scans were correctly labeled non-exhaustive. A rule treating any successful traversal as exhaustive would mislabel all five. |

## Reproduction and regression verification

Run from the checkout root in the existing PowerShell environment. The backend process uses a disposable SQLite file and test-only signing key.

```powershell
$python = (Resolve-Path '.runtime/python/cpython-3.12.14-windows-x86_64-none/python.exe').Path
$env:PYTHONPATH = (Resolve-Path '.venv/Lib/site-packages').Path
& $python -m pytest -q -rs --strict-config --strict-markers tide-research/enterprise-tests tide-research/benchmarks/enterprise/tests -o cache_dir=.pytest_cache/r7-workflows

Push-Location tide-research
& $python -m benchmarks.enterprise --output benchmarks/enterprise/results/r7-fixtures.json
Pop-Location

& $python -m pytest -q -rs --strict-config --strict-markers tide-research/reasoning-tests tide-research/benchmarks/evidence_support/tests -o cache_dir=.pytest_cache/r7-r5
& $python -m pytest -q -rs --strict-config --strict-markers tide-research/agent-tests tide-research/benchmarks/agents/tests -o cache_dir=.pytest_cache/r7-r6
$env:AEKOS_R4_LIVE = '1'
& $python -m pytest -q -rs --strict-config --strict-markers tide-research/model-tests tide-research/benchmarks/adaptive/tests tide-research/planner-tests tide-research/tests -o cache_dir=.pytest_cache/r7-existing

$run = '.pytest_cache/r7-backend-' + [Guid]::NewGuid().ToString('N')
$env:POSTGRES_URL = 'sqlite:///' + ($PWD.Path.Replace([char]92, [char]47) + '/' + $run + '.db')
$env:JWT_SECRET = 'r7-test-only-signing-key-0123456789abcdef'
& $python -m pytest -q backend/tests -o cache_dir=.pytest_cache/r7-backend --basetemp=$run

git diff --exit-code 8bf84f9 -- backend frontend docker
git diff --exit-code HEAD -- tide-research/tide tide-research/tests tide-research/adaptive_planner tide-research/planner-tests
```

R7 tests returned 66 passes. During development the lineage test initially expected the removed duplicate to increment R5's retained-duplicate count. The corrected assertion checks the recorded `redundant_lineage` decision and zero retained duplicates. R6 returned 60 passes and R5 returned 66. The combined R4/R3/R2/TIDE suites returned 231 passes and five skips. The Ollama check timed out and the four real-adapter/oracle AT01 lanes were unconfigured. The isolated backend returned 166 passes with its existing Starlette/httpx deprecation warning. The Phase 1 and evaluator comparisons passed. Git reported a line-ending warning in the pre-existing R2 evaluation working copy. The recorded R3–R6 source fingerprints and the R7 artifact source fingerprints matched the workspace.

## Handoff and readiness

| Owner | Remaining integration work |
| --- | --- |
| Abhishikth | Bind the workflow registry to reviewed adapters, preserve coverage semantics and rerun the same independent fixtures. Measure real local inference before evaluating model-proposed plans. |
| Arnold | Supply certified scoped temporal adjacency, canonical relationship identities, explicit service-to-issue links and one consistent snapshot across graph and exact projections. |
| Alen | Supply authorized diagram and other multimodal derivatives, source locators, held-out independent judgments and the separate exact oracle. |
| Antony | Supply current pinned tool authorization, coverage-aware ACL inputs, A3 exact evidence handoff, approval enforcement and a revocation-safe dispatch seal. |

The standalone interfaces and fixtures are ready for consolidated intelligence integration tests. Further standalone workflow expansion is unwarranted until real adapters, independent judgments and metered inference expose a concrete gap. Production exposure, full M1, AT01, M2 and the formal M3–M6 gates remain open.
