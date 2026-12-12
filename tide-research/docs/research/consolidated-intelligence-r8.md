# R8 consolidated intelligence and production readiness

R8 provides one internal Python entry point for exact questions, ranked evidence questions, historical comparison, multimodal verification and the four R7 workflows. The entry point composes the existing R2 planner, fresh TIDE evaluator, R4 model boundary, R5 verifier, R6 scheduler and R7 workflow registry. It adds no API endpoint or production release path. The same read-only scheduler owns authorization checks, plan execution, cancellation, cumulative budgets and terminal state across the supported requests. [Unified entry point](../../intelligence/entry.py) · [R6 contracts](bounded-agent-runtime-r6.md) · [R7 workflows](enterprise-workflows-r7.md)

## Repository and team availability

The checked-out `abhishikth-phase-2` is at `3694bc1daeb96163f2ec2bf6111d4d9d11127bdb` with the earlier research files in the working tree. The remote lists nine heads. Its published R7 tip is `8a69f140edc27243472b59a1e94fbe08412d90c0`. All **69 paths** in the remote tip's delta from the local HEAD matched the worktree in canonical Git form before R8. The check used `git ls-remote --heads origin` and fetched the advanced head into `.pytest_cache/r8-remote-inventory` for inspection. The usual sandbox network connection failed. The approved read-only remote operations succeeded. The checkout and its refs were preserved.

| Owner or reference | Exact branch and tip | Available implementation and integration status |
| --- | --- | --- |
| Abhishikth | `abhishikth-phase-2` `8a69f140edc27243472b59a1e94fbe08412d90c0` | Published baseline contains B0, the AT01 harness, R1 design and R2–R7 research. R8 composes the compatible local files. |
| Arnold | `50-percent-arnold` `400274fdfff087245a442957cc849182f2bec731`, `backend` `e0f283537b4293199c4b2f7f08eacfe2d58ff35a` | Phase 1 and backend foundations. No certified Phase 2 ledger, read adapter, temporal graph coverage certificate or atomic fence implementation was found on these refs. |
| Antony | `thirty-percent` `51fc206e00b574307baf0946bd410730cdb8feaf` | Phase 1 ingestion tip. The inventory has no separate Antony Phase 2 head. The available refs provide no A3 resolver, current-policy pin or dispatch seal. |
| Alen | `alen-phase-2` `01c79be002482911584753aad4b7839f8724b19b`, `feature/connectors-alen` `31cb0bd330f7e1f94f44c4ed03f65833736e9082`, `feature/github-connector-alen` `b9e288ce64751edea8b6861a0299c46fb4002b7e` | Architecture r2 and the specifications plus separate connector work. No executable independent oracle, reviewed guard generator, authorized multimodal extractor or visual retrieval adapter was found. |
| Baselines | `main` `8bf84f9d887808e2a3824e33fcc71ffb70ecd69b`, `fifty-percent` `3273f1dfa25c0db5ed42c546b0820fb247ffd94a` | Preserved reference heads. Backend, frontend and Docker parity was checked against `8bf84f9`. |

## Architecture and compatibility repairs

| Boundary | Shared types and R8 behavior |
| --- | --- |
| Admission | A trusted caller supplies R6 `Task` and a typed `Exact`, `Question` or `Investigation` request. The entry point checks query authority, scope, modality, pinned time and exact binding before a provider call. Descriptors retain R6 permission, capability, approval and effect checks. |
| Exact and ranked acquisition | R2 runs through its existing R6 adapter. An exact read carries a native `Outcome`, including the immutable snapshot, mapping where required and full witnesses. A ranked read binds R2 evidence identities to R5 artifacts and checks that required inputs actually arrive. The default protects the whole declared evidence catalog. A trusted source configuration can declare a smaller required subset when it can establish which candidates are optional. |
| Historical comparison | R6's existing retrieval adapter expects one temporal point per execution. R8 gives each historical read its explicitly declared R5 requirement point in a child context. The authority, capability, remaining deadline, cancellation and accounting stay attached to the parent. The verifier sees both original citation points. An unexpected lane point fails before retrieval. |
| Verification and format | R5 determines supported claims, contradictions, calculations and abstention. R7 reports reuse the same admitted response as their context. Native diagrams retain edge locators, tables retain cell locators, and transcript findings retain intervals. A known opposing record omitted by a provider prevents verification of the reduced batch. One-item reasoning context still preserves the two known contradiction citations in the existing rollback fixture. |
| Buffered model step | The optional text-only R4 draft runs inside an R6 tool lease with an explicit model capability. It rechecks the fact and source policy and data fence before and after inference. Its shape is validated locally, and the candidate remains volatile. R5 independently verifies the required claims. The draft cannot grant permissions or supply supporting evidence. |
| Handoff | All result variants pass through R6 current-policy and scope checks and R8's trusted dependency-fence check. The historical point stays pinned. A relevant correction, stale dependency, unavailable fence or policy change withholds the affected result and exact inputs. A scoped fence can preserve an unaffected result after unrelated data updates. The result remains `internal_only`. |

These are additive integration repairs. Earlier planner, evaluator, model, reasoning, agent and workflow sources and benchmark labels were preserved. R8 introduces no replacement engine. R6 audit metadata stays on the administrative side. It can include timing and counts from operations authorized at an earlier phase, so it must stay out of ordinary denial or abstention payloads. Provider and evidence output checks reject malformed inline images, untrusted schema shapes, altered time bindings and catalog omissions. The unified API accepts no arbitrary file path, remote model URL, unrestricted tool, or executable instruction from a prompt. Same-process trusted provider code still needs worker isolation for production use.

### Resource accounting

Each retrieval or verification step reserves part of the same R6 workflow budget. R8 binds comparative reads to the available resources remaining after any trusted embedding work. R2 supplies retrieval-call and CPU reservation estimates. The R4 draft lease bounds the cumulative input and output tokens, calls, bytes, repair attempts and remaining time. Failed or incomplete provider stages settle usage with the R6 ledger. Missing usage is conservatively charged against the allocation. Required prompt evidence must fit. Report formatting adds no new retrieval or inference. Tool and workflow deadlines remain cooperative.

The structured repair fixture used one retrieval plus **two mock inference calls**. Its ledger recorded 60 input and 8 output tokens. When allocated only one model call, the invalid first response consumed that call and no repair fired. When the parent could not reserve the explicitly configured model allocation, no tool fired. Retries and replanning continue to use the existing R6 cumulative bounds. R8's predefined direct plans use one revision.

## Actual modes and local diagnostic results

| Mode | Verified or blocked boundary |
| --- | --- |
| A. Controlled fixtures | 28/28 integrated scenario outcomes and 12/12 shared revocation labels matched. Includes R4 structured repair over an in-memory HTTP transport. No live generation occurs in these fixtures. |
| B. Local | A real cached CPU `BAAI/bge-base-en-v1.5` at `a5beb1e3e68b9ab74eb54cfd186867f64f240e1a` embedded an authorized two-document fixture and the question inside the R6 lease. The selected source passed R2 retrieval and R5 verification. The ledger charged two embedding calls, 34 tokenizer-counted input tokens and one retrieval. The model has a 512-token window and 768 dimensions. The result artifact stores model load, document/query embedding, integrated wall and process peak RSS measurements. Corpus, policy, source reader and dependency fence remain fixtures. |
| C. Team integration | Blocked. No certified store, pinned policy and dispatch, independent oracle or authorized multimodal reader was available in the inspected refs or configured AT01 environment. |

The Windows host reported eight logical CPUs, approximately 7.44 GiB total RAM, and a GeForce GTX 1650 with 4 GiB VRAM and driver 555.97. The R8 run used Torch 2.14.0 on CPU with two Torch threads. This sample took 12.50 seconds to load the model and 325 ms for the integrated request after loading. Peak process RSS was about 829 MiB. That peak covers the host process and supplies no generative model memory measurement. [Persisted local telemetry and fixtures](../../benchmarks/integration/results/r8-consolidated.json)

Ollama failed before model discovery. The version GET against its configured `127.0.0.1:11434` returned curl exit 7 after about 1 ms both inside and outside the sandbox. The probes found no Ollama process or command, executable in the two checked install locations, default model manifests, or standard Windows app/server logs. No host or model-directory override was set in the checked environment. The existing R4 test still categorized its discovery probe as a timeout. The 5-second discovery probe and the R4 generation profile's 60-second/15-second total/idle settings do not resolve a missing listener. Ollama version, tag metadata, model loading, generation, streaming, cancellation during generation and model memory are unverified.

To reopen the live pilot, use an approved Ollama installation on loopback, verify `/api/version` and `/api/tags`, and pin the digest of an already installed approved local model. Verify local-only configuration before enabling the R4 offline attestation, then run the existing R4 pilot with a separate configuration. No software, driver, firewall or global runtime changes were made. [Ollama on Windows](https://docs.ollama.com/windows) · [Loopback and local-only settings](https://docs.ollama.com/faq) · [R4 pilot and reproduction](local-model-inference-r4.md)

No real team multimodal pipeline was available. Native typed text, tables, charts, explicit diagram edges and timestamped transcript fixtures worked; R5 validates image bytes and locators and abstains when a raster or keyframe lacks authorized interpretation or interval coverage. OCR/page image derivation, visual indexing, video extraction and actual VLM inference remain integration work. The proposed adapter must carry canonical source and revision, authorized derivative and root lineage, time basis, and the matching page, cell, edge or media locator.

## Exact semantics, revocation, and production exposure

The TIDE specification distinguishes the fresh B0 evaluator from A3's guarded reuse/fresh resolution and release boundary. Structured dispatch is sealed at a defined linearization point. Application inference occurs outside the transaction and requires rechecking policy, relevant data stamps and temporal compatibility before authorized handoff. A3 does not grant answer-generation authority. No team A3 implementation was available to certify. R8 confirms the experimental handoff preserves AND over the four resolver atoms and OR across complete witnesses. The JSON round-trip preserves both nested alternatives, source and fact version, authorization and temporal binding. Exact List and Count carry the same visible membership and evidence. Exact data does not pass through a draft prompt. [TIDE specification](../../../docs/phase%202/TIDE_Technical_Research_Specification_v1.0.docx) · [C-06 and C-17](../tide-shared-contracts-proposed-v1.md)

The shared fixture exercised two authorized witnesses, one revoked, both revoked, missing ACL coverage, outage, inference and handoff changes, repeated policy changes and fresh data rebinding. Two revoked witnesses matched the control with no readable links. R8 added policy changes during retrieval and a buffered mock draft, after genuine synthetic approval, before final handoff, a resource denial, and relevant versus unrelated data changes. A denied upstream result cannot reach a dependent verifier. These are sequential fixture interleavings. Real concurrent release, data-fence atomicity and timing non-interference are blocked pending team integration. Nothing here establishes a race-free release guarantee.

Source review confirmed that Phase 1's legacy `/knowledge/search` mounts without an authenticated principal dependency or caller-bound scope at the handler. That is a production exposure blocker. The route was reviewed statically, and the preserved baseline was not exercised as an exposed deployment. Antony and the API owner must bind the authenticated principal, enforce connector and source scopes at the reader, and verify integration denial and redaction before enabling it. [Preserved handler](../../../backend/api/knowledge.py) · [Router mounting](../../../backend/main.py)

### Proposed production boundary, pending owner approval

| Area | Boundary and contract |
| --- | --- |
| Query and exact results | Reuse FastAPI authentication and request validation. Derive principal, roles and permitted connector scope server-side. Parse exact templates through the existing typed B0/A3 interface. Return native proof groups and pinned context through an authorized serializer. |
| Ranked evidence, workflows and reports | Return versioned typed, verified internal results with coverage and safe failure categories. Evidence Explorer, generated prose, citations and report exports consume the same source-authorized evidence identity and revalidate at dispatch. Revoke or regenerate the draft when its basis changes. |
| Capabilities and cancellation | Advertise only verified operations for the caller and deployment. Bound work using existing budgets. Use an authenticated, workflow-bound cancellation operation with idempotent handling and a separate staff-only audit representation. |
| Authorization and frontend compatibility | Obtain a real seal with a defined release point before serializing bytes. Buffer evidence-bearing streams. Keep earlier frontend routes and answer fields behind their existing compatibility layer, and add structured representations only after the API and frontend owners review the contract. Public errors and traces must omit hidden resources, candidate counts and infrastructure details. |

## Benchmarks, AT01, and Algorithm A4

| Inventory | Evidence class and readiness |
| --- | --- |
| TIDE and AT01 v1 | Four canonical template fixture families and 94 synthetic fresh comparisons. Actual real-store, real-policy, combined and independent-oracle lanes remain unconfigured. The focused AT01 harness returned 5 passed and 4 skipped. No AT01 acceptance was established. |
| R3 `aekos-adaptive-v1` | Development and held-out route simulations, synthetic costs, sensitivity runs and a separate local scoped embedding measurement. The three frozen irrelevant-evidence cases still abstain through R8. The original sanitized outputs from the cache are archived byte-for-byte. |
| R4 `r4-model-config-v1` | Real CPU BGE pilot with separate mocked generative protocol tests and unavailable local Ollama. |
| R5 `aekos-evidence-support-v1` | Deterministic structured reasoning and fixture evidence labels; development, tuning and held-out cases. No actual VLM judgments. |
| R6 `aekos-agents-v1` | Predefined and scripted workflow outcomes. Source and result hashes preserved. |
| R7 `aekos-enterprise-workflows-v1` | Development, held-out and security outcomes; 49 provisional labels and the shared revocation matrix. |
| R8 `aekos-integration-v1` | 28 integration outcomes, 12 inherited revocation controls, and one actual offline embedding composition. The scenario sets reuse earlier fixtures, so their counts do not measure independent system accuracy. |

The frozen configuration records source checks against prior manifests, label and fixture hashes, concrete package versions and prior measured results. [Frozen input inventory](../../benchmarks/integration/results/r8-frozen-inputs.json) · [Original R3 archives](../../benchmarks/integration/results/r3-frozen-artifacts.zip) · [Consolidated results](../../benchmarks/integration/results/r8-consolidated.json)

A matched GraphRAG comparison still needs a common authorized corpus and query set, equivalent output/evidence instructions and context budgets, pinned generator and device placement, and held-out support and retrieval labels reviewed independently. Preserve `8bf84f9` as the GraphRAG control. Compare fixed retrieval, adaptive retrieval, verification and workflow variants only where the same answer obligations apply. Keep retrieval/inference time separate from scheduling overhead and simulated costs. The real guarded TIDE provider remains unavailable, so that comparison has no defensible measured result yet.

A4 is design-ready for review and blocked for implementation. The R1 strategy is cost-aware admission into a bounded store of complete A1 bundles. It requires full M1/AT01 acceptance, explicit M2 authorization, a measured guarded T0 path and a reviewed independent differential plan. The team must settle empty-result and join guards, dependency indexes, atomic publication and invalidation, repair under crashes and policy races, principal-scoped byte accounting including indexes, and workload estimates and controls. A4's cost selection cannot validate evidence or authorize its release. [R1 scope and gate](a4-research-design.md) · [Phase 2 AT01 and milestone requirements](../../../docs/phase%202/AEKOS_Phase2_Master_Technical_Specification_v2.0.docx)

## Reproduction and regression results

Run from the checkout root with the current Python 3.12.14 and existing environment. Omit `--local` for the deterministic fixture/MockTransport modes. The local option uses the pinned cached BGE model under offline flags and writes measurements separately inside the sanitized result.

```powershell
$python = (Resolve-Path '.runtime/python/cpython-3.12.14-windows-x86_64-none/python.exe').Path
$env:PYTHONPATH = (Resolve-Path '.venv/Lib/site-packages').Path
Push-Location tide-research
& $python -m benchmarks.integration --local --output benchmarks/integration/results/r8-consolidated.json
Pop-Location

& $python -m pytest -q -rs --strict-config --strict-markers tide-research/integration-tests -o cache_dir=.pytest_cache/r8-integration
& $python -m pytest -q -rs --strict-config --strict-markers tide-research/enterprise-tests tide-research/benchmarks/enterprise/tests -o cache_dir=.pytest_cache/r8-r7
& $python -m pytest -q -rs --strict-config --strict-markers tide-research/agent-tests tide-research/benchmarks/agents/tests -o cache_dir=.pytest_cache/r8-r6
& $python -m pytest -q -rs --strict-config --strict-markers tide-research/reasoning-tests tide-research/benchmarks/evidence_support/tests -o cache_dir=.pytest_cache/r8-r5
$env:AEKOS_R4_LIVE = '1'
& $python -m pytest -q -rs --strict-config --strict-markers tide-research/model-tests tide-research/benchmarks/adaptive/tests tide-research/planner-tests tide-research/tests -o cache_dir=.pytest_cache/r8-existing
& $python -m pytest -q -rs --strict-config --strict-markers tide-research/tests/test_at01_integration.py -o cache_dir=.pytest_cache/r8-at01

$run = '.pytest_cache/r8-backend-' + [Guid]::NewGuid().ToString('N')
$env:POSTGRES_URL = 'sqlite:///' + ($PWD.Path.Replace([char]92, [char]47) + '/' + $run + '.db')
$env:JWT_SECRET = 'r8-test-only-signing-key-0123456789abcdef'
& $python -m pytest -q backend/tests -o cache_dir=.pytest_cache/r8-backend --basetemp=$run
git diff --exit-code 8bf84f9 -- backend frontend docker
git diff --exit-code HEAD -- tide-research/tide tide-research/tests tide-research/adaptive_planner tide-research/planner-tests
```

R8 integration tests returned 42 passes. R7 returned 66, R6 returned 60, R5 returned 66, R4/R3/R2/TIDE returned 231, and the backend returned 166. That is **631 passes and 5 skips**, counting the AT01 focus run only once. The backend still emits the Starlette/httpx deprecation warning. Initial draft fixture runs correctly rejected a zero-model parent reservation and then a non-versioned mock discovery response. The fixture now requests its model reservation explicitly and sends the versioned protocol shape. Phase 1, evaluator parity and prior artifact fingerprint checks passed.

## Team handoff and shortest path

| Owner | Next testable delivery and approval |
| --- | --- |
| Arnold | Provide the certified snapshot and temporal graph readers and the dependency/transaction fence. Prove scope completeness and atomic reads under corrected facts and source changes. Review C-04/C-05 and the store-owned atomic unit of work. Blocks real-store AT01 and guarded installation. |
| Antony | Provide pinned principal/resource/fact/provenance authorization with deny precedence and a documented A3 dispatch linearization point. Prove release and tool authorization under controlled revocation interleavings, review C-06/C-17 and close the legacy route exposure with the API owner. Blocks the real-policy lane and production release. |
| Alen | Provide an independent four-template oracle and authorized derivative/source-locator fixtures. Review held-out labels and replay comparisons independently. Review the witness and guard interface before later A1 work. Blocks the oracle lane and production multimodal validation. |
| Abhishikth | Own the frozen B0 baseline, comparator, registry and budget/verification regression suite. Wire reviewed adapters and resolve any genuine interface mismatch. Repeat the measured comparison only after provider and judgment equivalence. Standalone feature development can stop. |

Agree and pin the shared contracts, wire the three AT01 adapters, and close real fresh correctness with independent results before approving any guarded implementation. Then verify the transaction and dispatch protocol under concurrency and complete the API/security review with the relevant owners. Meter approved local generation separately when available. Start A4 only after its explicit authorization and prerequisites. Full M1, AT01, M2 and subsequent formal milestones remain open.
