# R6 bounded enterprise agent runtime

## Architecture decision

**Accepted for the standalone milestone.** Use a sequential native Python DAG scheduler and explicit typed tool contracts. Keep plan proposals outside the authority boundary. Reconsider LangGraph when a demonstrated workflow needs durable pause and resume, or branching beyond the current DAG and bounded replanning. Reconsider MCP when a reviewed tool needs to interoperate across process or implementation boundaries.

| Concern | Native Python and typed tools | LangGraph | MCP |
| --- | --- | --- | --- |
| Dependencies and state | Existing Python stack. A typed plan, private in-memory ledger, and versioned audit view. | Adds the LangGraph package. Nodes consume and update graph state. Persistence uses a checkpointer and thread identity. | An interoperability protocol. Tool discovery and invocation use declared schemas, and each host owns workflow state. |
| Determinism and branching | Sequential topological order with deterministic tie-breaking and finite status branches. | The graph can encode deterministic paths and conditional edges. Node behavior and external calls determine reproducibility. | The host chooses invocation order, branching and replay. |
| Recovery, checkpointing and cancellation | Per-call typed retry and cooperative deadline checks. Process-local state and audit snapshots. | Checkpoints support recovery and interruption. An interrupted node restarts on resume, so work before the interrupt needs replay-safe behavior. Active providers still need independent cancellation contracts. | Cancellation is a protocol notification subject to recipient capabilities. The host still owns retries, checkpointing and terminal workflow state. |
| Approval and authorization | A trusted approval callback receives a bound challenge. The scheduler checks policy independently before calls and handoff. | Interrupts support human-in-the-loop input. Enterprise approval binding, identity and resource checks remain application logic. | The tool spec recommends user control and cautions against trusting annotations from untrusted servers. The host still validates capabilities, effects and current policy. |
| Testing and AEKOS integration | Fixture callables exercise the same scheduler and adapters. R2, R4 and R5 types stay in process. | Local execution is available. Wiring existing contracts plus replay and checkpoint behavior increases what R6 must test. | Additional lifecycle, schema compatibility and transport tests. Binding a remote tool to TIDE provenance and Antony's current policy would require a vetted adapter. |

Primary references for the framework comparison. [LangGraph overview](https://docs.langchain.com/oss/python/langgraph/overview), [persistence](https://docs.langchain.com/oss/python/langgraph/persistence), [interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts), [MCP tools, revision 2025-11-25](https://modelcontextprotocol.io/specification/2025-11-25/server/tools), [MCP cancellation](https://modelcontextprotocol.io/specification/2025-11-25/basic/utilities/cancellation).

## Contracts and execution

The trusted caller interprets the request into a `Task`. The task carries opaque workflow and agent IDs, the canonical TIDE `AuthorizationContext` and `SnapshotPoint`, trusted scope, permissions, capabilities, modalities, resource limits, and an optional exact R2 query binding. A proposer receives only `PlanningTask` with question, partial policy and exactness, plus typed feedback on later revisions. The provider boundary is ready to accept R4 structured JSON bytes. The benchmark uses predefined plans and scripted revisions.

| Contract | Validation and responsibility |
| --- | --- |
| `Plan`, `Step`, `Ref`, `Condition` | Plan version 1 declares a final step, dependencies and optional status guard. R4 strict JSON parsing rejects duplicate members, unknown fields, oversized input and unsupported versions. Proposals are limited to 32 KiB, at most 64 steps, and at most 16 arguments per tool. A value is a bounded scalar or a whole-result reference to a required predecessor of the correct type. Selector strings must be in the registered allowlist. |
| `ToolId`, `Descriptor`, `ToolRequest`, `ToolResult` | The registry resolves exact name and version and declares input/output kinds, capability, permissions, scope, modalities, effect, resource reservation, timeout, retry limit and optional approver. The scheduler creates the resolved request with read-only arguments. A tool result carries a typed value or failure, exclusive usage when reported, and a partial marker. |
| `EvidenceBatch`, `Outcome`, `Response`, `ValidatedReport` | Reuse R5 artifacts and verification, R2 retrieval outcomes, and native TIDE exact proofs. Authorization context, snapshot, source revision, derivation lineage and locators stay attached to the evidence. Corresponding resource scope and fact dependencies are checked again at admission and handoff. |
| `Limits`, `Usage`, `Cancellation` | A single workflow ledger governs the cumulative wall deadline, iterations, steps, calls and retries. The eight usage dimensions are CPU estimate, retrieval calls, inference calls, input tokens, output tokens, admitted evidence items, evidence bytes and context bytes. R4 provides the cancellation token. |
| `ApprovalRequest`, `ApprovalDecision`, `Result`, `Event` | A trusted approval port answers a one-use challenge. The result has a terminal state, typed failure, optional internal payload, exact inputs, and a redacted trace. The in-memory checkpoint has its own schema version and carries no payload. |

The available adapters use R2 `Planner.run` for authorized retrieval and the standalone fresh exact evaluator, and R5 `Engine.run` for coverage, claim checks and conflict handling. The project fixture derives a typed table from exact issue and ownership results and passes verified values into the R5 report validator. Retrieval and reasoning use bounded local fixture providers with inference disabled. A new adapter version can coexist in the registry. Unknown versions fail validation. Checkpoint version 1 is an audit projection with no migration or restore path.

| State | Allowed forward transitions |
| --- | --- |
| Created → Planning → Validating → Ready → Running | Every revision passes preflight before the first call. |
| Running → Waiting for approval → Running | A read with a valid approval challenge may proceed. Denial, expiry, missing decision and cancellation terminate the workflow. |
| Running → Verifying | The scheduler records work, skips and failures for the revision. The final handoff rechecks authorization and completion conditions. |
| Verifying → Planning, Completed or Partial | Replan only for recoverable failures or incomplete evidence within the remaining bounds. Partial results require the task's explicit permission. |
| Any nonterminal → Failed, Abstained, Cancelled or Budget exhausted | These are terminal. An abstention can include internally authorized conflicting citations or unanswered findings. A failure, cancellation or exhausted budget withholds the payload. |

Terminal state is immutable. Each workflow ID can be started once per runtime store. The R6 caller runs workflows sequentially and owns the lifetime of the in-memory store.

## Scheduling, budgets and correctness

For each revision, let \(G=(V,E)\) contain edges from each required or conditional predecessor to its dependent. Prior revision results are fixed inputs. Preflight verifies registry membership, effects, permissions, scope, modality, reference types, dependencies and a single designated final sink of the appropriate kind. It sums one reservation per candidate step, including conditional branches. This conservative preflight can reject a plan whose realized branch would have fit.

Kahn's algorithm with a min-heap orders the new steps by alias among equally eligible steps and defers the final sink until all other steps have settled. If fewer than \(|V|\) steps can be ordered, the revision contains a cycle. A step is eligible only when every required predecessor succeeded, its status guard matches, resolved arguments validate, its registered tool is authorized, capacity is available and the workflow is live. Failed dependencies and unmet guards produce visible skips. Independent steps can run after recoverable failures. An alternative can inspect a failed or partial predecessor's state without requiring that predecessor to succeed. A verifier receives all retained evidence, including evidence omitted from the proposal's argument list. The final handoff checks that the result accounts for all gathered artifact keys.

For resource limit vector \(B\), charged usage \(U\), and one in-flight lease \(L\), admission requires \(U+L\leq B\) componentwise. The runtime executes one call at a time and closes the lease on success or failure. It separates the adapter's own reported cost, checked nested debits and admitted evidence volume. Without reliable usage it charges at least the full reservation and any known higher floor. Each retry takes a new lease against the same ledger. The runtime records a detected overrun and stops before another call or result handoff. R2 CPU reservations serve as estimates. Evidence byte estimates use the R5 context serialization size plus identity overhead, or native exact witness representations. This ledger does not claim OS-level memory or CPU enforcement.

Only declared retry-safe operations can retry provider unavailability or timeout, up to the descriptor limit and the global retry cap. A failed dependency, exhausted transient recovery, missing evidence or a contradiction can prompt one more validated revision when the cumulative limits allow it. Authorization and policy faults, invalid approval, snapshot mismatch, cancellation and budget exhaustion fail closed. Prior aliases cannot be redeclared. A digest of tool identity and canonical arguments, including referenced action identities, blocks repeated calls across revisions. A revision with no new invocation cannot sustain replanning. The proposal and tool APIs expose no recursive agent invocation.

Termination follows from the finite DAGs and monotonically increasing plan, step, call and retry counters. Supported caps per workflow are 4 revisions, 64 executed steps, 128 invocations and 32 retries. Each proposal must also fit the cumulative monotonic deadline. If each synchronous policy, planner, approval, dispatch and tool callback returns, the scheduler terminates after bounded work and discards results received after the deadline. A callback that never returns can block the process. Hard cancellation for arbitrary provider code requires future isolation and enforceable provider deadlines.

Ordering takes \(O(E+V\log(V+1))\) time and \(O(V+E)\) graph space per revision. With \(I\) attempts, fixed-width ledger and trace updates take \(O(I)\). For \(A\) retained ancestry entries per pass, \(F\) inspected facts, sources and citations, and \(D\) bytes inspected during normalization, accounting or validation, evidence overhead depends on the aggregate across calls. Exact witness de-duplication compares distinct exact object identities and can take \(O(A^2)\) per merge. Citation validation also scans the relevant table rows, columns, or diagram edges for non-anchor locators. Tools add their own retrieval and reasoning costs. Space retains the graph, \(O(I+V_\text{all})\) trace and step records, evidence payloads, and lineage references. The in-memory retained bytes estimate does not bound transient allocation inside a tool. These are design arguments exercised by regression tests.

## Evidence, authority and checkpointing

- **Evidence integrity.** Validate value kinds, output modalities and snapshot/authorization stamps. Conflicting payloads with the same evidence identity are invalid. R5 checks provenance, derived lineage, coverage and contradictions. The runtime checks citation identity, source revision, point and typed table/diagram locations against admitted artifacts. Completion relies on the registered R5 verifier for semantic support, and reports must use that verified response. Arbitrary third-party Python callbacks would need review and isolation before registration. Exact completion hands back the native value, matches the trusted query and snapshot binding, and preserves every evaluator witness. Supporting exact results stay attached to the verified project report.
- **Scope and effects.** Check read-only effect, required capabilities, permissions and modalities before execution. Resolve selectors against caller-owned bindings. Authorization rechecks resource scope, fact tenant and current policy epoch at intake, before nested reads and combinations, after receipt and before final handoff. A denial, unavailable policy and changed epoch are distinct outcomes. Source bytes are processed as evidence and cannot introduce new steps, approval, tools, network destinations or executable arguments. The registry exposes no shell, Python evaluation, general network, query or filesystem tools. Same-process trusted adapters and fixture callbacks retain normal Python privileges.
- **Approval.** A trusted synthetic approver receives a nonce, operation, canonical parameter binding, current authority and expiry. The binding covers workflow, agent, authority, tool scope, snapshot, revision, step ordinal and resolved action fingerprint. Approval expires at the earlier of 30 seconds or the workflow deadline. Verify approver, nonce, exact binding, status, expiry and single use. Recheck policy after approval. Approval cannot change the read-only gate. The port is synchronous, with no authentication transport, persistent challenge or cross-process resume.
- **Dispatch.** Result status `internal_only` is distinct from production authorization. The synthetic dispatch callback can refuse a payload, including a conflict result. Callback success remains internal. The prototype has no Antony-issued dispatch seal and no atomic concurrent-revocation guarantee at serialization and handoff. See the proposed current-policy and response release contracts. [M1.5 and AT01 readiness](../m1-5-at01-readiness.md).
- **State and observability.** Private state retains validated results, evidence references, plan revisions and a cumulative ledger. The version 1 audit projection uses workflow identity, an opaque policy reference and epoch, state and step ordinals, registry IDs and versions, retry counts, timings, reservations, debits, evidence counts and failure categories. Keep traces and checkpoints on the administrative side. User-visible output comes from the separately checked workflow payload. Raw prompts, proposal aliases, source names, credentials, evidence IDs and approval parameters are absent from the audit projection. A future durable store needs an atomic transition with expected revision, ledger and attempt updates, durable nonce consumption and terminal identity, idempotency under retry, protected evidence handles and reauthorization of principal, epoch, scope and snapshot on resume.

## Demonstrations and benchmark

| Workflow | Executed path and outcome |
| --- | --- |
| A. Knowledge investigation | R2 first read → R5 insufficient coverage → conditional second read → R5 verifies two claims with citations. |
| B. Engineering dependencies | Read two authorized structured edge records → R5 reaches the target via both explicit edges and preserves both locators. |
| C. Project report | Fresh exact issue count and authorized ownership mapping → deterministic table → R5 validates two quantities → structured report and chart with both native exact inputs attached. The count result preserves two versioned witnesses for one business issue. |
| D. Conflicting observations | Two sources disagree → R5 retains both observations and returns an abstention with contradiction citations. The benchmark also exercises a proposal that omits one already-read source and a separate case with genuinely missing corroboration. |

`aekos-agents-v1` has 34 handcrafted fixtures. Terminal, call-admission and evidence labels are authored independently of runtime output. They are provisional and have no external review. The runner compares terminal and failure pairs, exact witness identities and versions, claim value and source pairs, whether prohibited steps fired, branch skips, authority and resource ledger behavior. The coverage denominator is the 10 fixture-labeled claims with expected supported values. Negative cases are kept in the artifact, with each case's limits and redacted trace.

| Metric | Recorded fixture result |
| --- | --- |
| Task correctness and correct terminal/failure pair | 34/34 each |
| Terminal distribution | 7 completed, 1 partial, 6 abstained, 17 failed, 2 budget exhausted, 1 cancelled |
| Required claim coverage and unsupported claims | 10/10, 0/10 unsupported |
| Claim-support precision and recall | 13/13 for both, using claim/source pairs |
| Invalid tool calls, forbidden early calls, invalid transitions and scope violations | 0 each |
| Budget | 0 undetected or continued overspends, 1 deliberate reported overrun detected and halted |
| Planning and recovery | 34 planning iterations across 34 workflows. 3 workflows replanned and 2 retried. 2 of 5 designated recovery cases completed. 1 repeated action blocked. 43 invocations, including 2 retries. |
| Inference | 0 model calls and 0 input/output tokens inside R6 |
| Timing | About 28 ms wall total in the persisted run, including local fixture tools. The Windows process CPU clock recorded zero increments across these short samples. Scheduler-only overhead and production latency were not measured. |

See the [sanitized fixture artifact](../../benchmarks/agents/results/r6-fixtures.json), [scenario definitions](../../benchmarks/agents/scenarios_v1.py) and [terminal labels](../../benchmarks/agents/labels_v1.py). Runtime timing is host-dependent. The detected overrun tests fail-closed behavior for a bad meter and remains visible in the export.

## Reproduction and regression verification

Run from the checkout root in PowerShell. The paths below are for the workspace's existing Python and dependencies. Use a disposable SQLite file and test signing key for the backend process.

```powershell
$python = (Resolve-Path '.runtime/python/cpython-3.12.14-windows-x86_64-none/python.exe').Path
$env:PYTHONPATH = (Resolve-Path '.venv/Lib/site-packages').Path
& $python -m pytest -q -rs --strict-config --strict-markers tide-research/agent-tests tide-research/benchmarks/agents/tests -o cache_dir=.pytest_cache/r6-agent

Push-Location tide-research
& $python -m benchmarks.agents --output benchmarks/agents/results/r6-fixtures.json
Pop-Location

& $python -m pytest -q -rs --strict-config --strict-markers tide-research/reasoning-tests tide-research/benchmarks/evidence_support/tests -o cache_dir=.pytest_cache/r6-reasoning
$env:AEKOS_R4_LIVE = '1'
& $python -m pytest -q -rs --strict-config --strict-markers tide-research/model-tests tide-research/benchmarks/adaptive/tests tide-research/planner-tests tide-research/tests -o cache_dir=.pytest_cache/r6-existing

$r6Run = '.pytest_cache/r6-backend-' + [Guid]::NewGuid().ToString('N')
$env:POSTGRES_URL = 'sqlite:///' + ($PWD.Path.Replace([char]92, [char]47) + '/' + $r6Run + '.db')
$env:JWT_SECRET = 'r6-test-only-signing-key-0123456789abcdef'
& $python -m pytest -q backend/tests -o cache_dir=.pytest_cache/r6-backend --basetemp=$r6Run

git diff --exit-code 8bf84f9 -- backend frontend docker
git diff --exit-code HEAD -- tide-research/tide tide-research/tests tide-research/adaptive_planner tide-research/planner-tests
```

R6 runtime and benchmark tests returned **60 passes**. During development, a Windows environment variable length limit interrupted the oversized JSON case because pytest included the parameter value in its test ID. Explicit short IDs fixed the test harness and the oversized proposal still receives a typed rejection. R5 returned **66 passes**. R4, R3, R2 and TIDE returned **231 passes and five skips** (49 model, 19 adaptive benchmark, 52 planner and 111 TIDE passes). The live Ollama check timed out and four AT01 integration lanes remain unconfigured. R3 and R5 benchmark tests have duplicate module basenames, so their runs are separate. Backend returned **166 passes** with the existing Starlette/httpx deprecation warning.

Phase 1 parity against `8bf84f9` and the evaluator/standalone planner comparison both returned clean. Source hashes recorded in the available R3 simulated manifest, persisted R4 and R5 results, and R6 fixture artifact matched the workspace (15, 11, 13 and 12 entries respectively). These checks cover the recorded source maps.

## Team handoffs and next milestone

| Owner | Integration requirement |
| --- | --- |
| Abhishikth | Maintain the plan and tool contracts, native scheduler, R4 proposal boundary, R5 completion checks and independent evaluation. Attach metered inference to a parent lease before accepting model-driven performance measurements. |
| Arnold | Supply authorized temporal, graph and structured-data readers with frozen snapshot and complete witnesses, and demonstrate parity of the real store path. |
| Alen | Supply authorized multimodal evidence, source locators and derivative lineage. Review held-out support and counterevidence labels independently. |
| Antony | Bind the authenticated principal, scope and current epoch to trusted tool requests. Provide policy availability and revocation behavior, approval identity and durable replay protection, administrative audit controls, and dispatch sealing with a concurrency-safe release protocol. |

R6 provides a standalone substrate for controlled R7 workflows. The next independently executable milestone is one fixture-based engineering impact workflow using the same read-only registry, with held-out dependency, contradictory-source and partial-coverage cases. Production readiness still depends on real provider enforcement, independent judgments, live inference measurement, and the current-policy and dispatch contracts. Full M1, AT01, M2 and the formal M3–M5 gates remain open.
