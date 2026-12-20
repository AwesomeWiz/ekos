# AEKOS Phase 2 — R4/R8 live model qualification and intelligence integration

Qualification and security re-review dates: 20–21 December 2026 (IST).

**Disposition:** GO for controlled local intelligence qualification publication after final security acceptance. Production model-backed evidence delivery remains gated.

## 1. Verified baseline and environment

The published durable fresh-query integration branch was verified against the remote at `e491d9851e76bbeebb71cf2b910f063789f9d96a`. The isolated local branch `feature/abhishikth-live-model-intelligence` starts at that exact commit. The separately maintained, untracked `tide-research/docs/phase2-architecture-readiness-audit-2026-12-20.md` is outside this milestone.

| Item | Observed |
| --- | --- |
| Platform | Windows 11, NT 10.0.26300.0, AMD64 Family 23 Model 24 Stepping 1 |
| CPU | 8 logical processors; 2 inference threads requested |
| RAM | 7,987,257,344 bytes (7.44 GiB), about 0.74 GiB free at the revised probe |
| GPU | NVIDIA GeForce GTX 1650, 4,096 MiB VRAM, driver 555.97, CUDA compute capability 7.5 |
| Python | 3.12.14 |
| Runtime | Ollama 0.40.22 |
| Generation model | qwen3:1.7b, qwen3 family, API parameter metadata 2.0B, Q4_K_M |
| Embedding model | BAAI/bge-base-en-v1.5, revision a5beb1e3e68b9ab74eb54cfd186867f64f240e1a |
| Embedding runtime | sentence-transformers 5.7.0, Torch 2.14.0 CPU float32 |

The existing model discovery returned digest `8f68893c685c3ddff2aa3fffce2aa60a30bb2da65ca488b61fff134a4d1730e7` and reported size 1,359,293,444 bytes. The installed model's six content blobs (including its nested manifest) were copied and individually hash-verified into an ignored, disposable model directory. The isolated runtime reported the outer manifest digest `0f45bae8cd2fec097cf09b400b078cf42388a1f5702f4058d2d6d641a09db46d`. The actual model weight blob is SHA-256 `3d0b790534fe4b79525fc3692950408dca41171676ed7e21db57af5c65ef6ab6`, 1,359,279,776 bytes. The two service-reported digests identify different manifest representations, so the measured profile pins the isolated digest explicitly. Substitution of the original service without requalification fails the digest check.

A cloud-disabled, loopback-only isolated Ollama instance used one loaded model, one generation slot, queue limit four, context length 2048, no history and no request debug logging. Vulkan initially stalled discovery; disabling Vulkan and selecting CUDA v12 resolved discovery and enabled the measured full GPU placement. No models were downloaded. The installed service on port 11434 was left running and its original digest was reverified after disposing of the isolated listener. Existing application databases, vector indices, models and credentials were preserved.

## 2. Model capability qualification

The machine-readable results are in [r4-r8-live-qualification.json](../../benchmarks/models/results/r4-r8-live-qualification.json). `model_runtime/live_local.py` adds qualification and a pinned adapter over the existing R4 transport. The historical implementation and benchmark records remain intact.

| Capability | Status | Evidence |
| --- | --- | --- |
| Discovery and model identity | Verified | Live tags/show/version, pinned manifest, verified local blobs and runtime |
| Text generation | Verified | Cold and three warm expected-answer probes |
| Chat | Verified in revised run | Single and multi-turn expected-answer probes; initial chat probe missed expected output |
| Unconstrained JSON | Disabled as a structured capability | Strict expected JSON check missed in both runs |
| Schema-constrained JSON | Verified on bounded enum/object schema | Successful strict validation and typed selection; invalid outputs rejected |
| Internal text streaming | Verified | One visible delta and complete expected output |
| Internal schema streaming | Verified | Nine structured progress events, zero raw text deltas, validated terminal object |
| Cancellation | Verified client termination | Actual cancellation after first visible delta, subsequent request succeeded |
| Timeouts | Verified | Real 150 ms budget yielded typed timeout; no answer returned |
| Context | Verified effective 2048 | 3000-byte overflow rejected before inference; reported 40960 context is unqualified |
| Malformed structured response | Verified rejection | Deterministic schema tests reject wrong choices, duplicate keys and extra fields |
| Runtime outage/restart | Verified | Isolated process stopped, typed timeout returned, exact digest/runtime recovered |
| Concurrent requests | Controlled behavior verified | Two client calls with distinct expected replies, one daemon generation slot; single-flight adapter rejects overlapping call |
| CPU text inference | Unqualified | No CPU generation measurement |
| Native image understanding, OCR, vision, audio, arbitrary tools | Disabled/unqualified | No visual model qualified and no new model download |

Verification requires observed successful runs, not merely discovery metadata. `measured_profile` checks per-operation probe outcomes and observed model placement. `QualifiedLocalText` rejects images and unverified operations, refuses overlapping work on one adapter instance, checks the pinned model/runtime before execution using R4 and rechecks after terminal success. Structured progress stays internal. The operator-supplied measurement and offline attestation assume trusted local runtime control. They do not provide cryptographic attestation of an arbitrary server, atomic protection against model replacement during inference, or global single-flight scheduling across adapter instances. Device placement is observed during qualification; immutable model storage, runtime isolation and requalification are needed for deployment.

## 3. Live latency and resource evidence

The reproducible runner is `benchmarks/models/live_qualification.py`. Synthetic short prompts, seed 7, temperature 0, thinking disabled, explicit GPU layer request 99 and two CPU threads were used. The revised run reports the measured values below. Both initial and revised runs are retained in the result artifact. Cold refers to unloading the model via the local API before inference and does not flush OS file caches.

| Workload | Client elapsed | Input/output tokens | Provider decode tokens/s |
| --- | ---: | ---: | ---: |
| Cold text | 8,250 ms | 23/2 | 60.90 |
| Warm 1 | 187 ms | 23/3 | 72.27 |
| Warm 2 | 157 ms | 24/3 | 83.05 |
| Warm 3 | 156 ms | 24/4 | 70.63 |
| Chat | 219 ms | 37/2 | 103.68 |
| Multi-turn | 265 ms | 61/3 | 68.74 |
| Schema | 594 ms | 23/9 | 24.84 |
| Text stream | 125 ms | 23/2 | 103.63 |
| Concurrent client A | 297 ms | 24/3 | 68.36 |
| Concurrent client B | 203 ms | 24/3 | 58.95 |
| Recovery after failure | 203 ms | 25/4 | 70.95 |

The reported 156–187 ms is the complete client-side duration of three individual warm, non-streaming generation calls (23–24 input tokens, 3–4 output tokens) through the qualification transport. The timer starts before local request and context validation and includes live model/version discovery, request encoding, loopback HTTP, provider processing and terminal response parsing/validation. It excludes the qualified application wrapper's later identity re-probe and application authentication, retrieval, R8, durable release and frontend work. Provider-reported warm load was 4.700–6.397 ms. The provider decode rate uses output token count divided by provider eval duration. Streaming first visible text includes discovery and transport and was measured separately. Non-streamed first-token timing is unavailable.

Provider-reported cold model load was 7.576 s (initial run 9.289 s); streaming first visible text was 109 ms. Client cancellation after first delta reached its terminal failure in 0.5401 ms. The 150 ms timeout returned in 156 ms with one attempted call and unknown token consumption. Context overflow performed zero model calls. Cancellation controls stop client consumption; they do not certify immediate provider computation preemption or queue eviction.

The measured process tree resident memory maximum was 834,945,024 bytes (~796 MiB) over 19 samples. NVIDIA system-wide peak GPU usage was 1,487 MiB and local model placement reported size and size_vram both 1,469,809,949 bytes at context 2048. Values are sampled resource observations rather than absolute allocator peaks. Process tree sampling includes the disposable server and children; GPU observations are system-wide. No percentile or general throughput extrapolation is justified by the very short responses.

For restart verification the disposable listener was stopped and a bounded real request failed closed with timeout. Restarting the same configuration made the listener ready in 2,563 ms, followed by a successful pinned generation in 5,172 ms including a provider load of 4,736.65 ms (21 input and 2 output tokens). The earlier approval-service delay was resolved through the normal approval process. Subsequent full backend and research tests used the recovered service.

### Reproduction

With the already-installed dependencies and an explicitly isolated cloud-disabled local server, set PYTHONPATH to the research directory and invoke:

```text
python -m benchmarks.models.live_qualification --url http://127.0.0.1:<isolated-port> --digest <verified-manifest-digest> --runtime 0.40.22 --gpu-layers 99 --threads 2 --server-pid <disposable-pid> --isolated-no-cloud --output <new-disposable-result.json>
```

The flag represents operator attestation of the isolated server configuration. The benchmark performs live calls and changes only the selected disposable server's loaded-model state. Test opt-ins are `AEKOS_LIVE_MODEL_PROFILE`, `AEKOS_LIVE_MODEL_URL` and `AEKOS_LIVE_BGE_PATH`; `AEKOS_LIVE_DEMO_OUTPUT` optionally captures sanitized demonstration measurements. The cache snapshot must already exist, offline mode enabled and backend environment isolated from enterprise credentials and data.

## 4. R4/R8 integration architecture and exact TIDE

| Path | Contract |
| --- | --- |
| `model_runtime/live_local.py` | Existing R4 validation, budgets, cancellation, local transport and strict output parser, with explicit text-device options and measured capability checks |
| `intelligence/live_text.py:select_plan` | Authenticated caller provides a finite catalog of trusted bound TIDE queries or registry workflow IDs and permitted phrases. Deterministic phrase match must be unique, then the model selects a schema enum. Revalidate schema, model identity, usage and agreement with the trusted catalog; recheck admission. |
| `backend/services/live_intelligence_service.py:LiveExactService.prepare` | Existing trusted principal resolution and controlled tenant catalog. The trusted caller pre-binds valid/transaction point and mapping; model selection yields a typed query into existing FreshQueryService.prepare. |
| `intelligence/live_text.py:run_buffered_question` | Model permission and capability, bounded lease and internal text DraftReview passed to existing R8 execute. |
| `intelligence/inference.py:review_draft` | R8 authorizes resources and facts, checks fence before/after draft, accounts model usage, validates response. R5 evidence verification determines findings and the candidate is volatile. |
| `backend/services/qualified_retrieval.py:projection_lane` | Canonical scoped BGE results with explicit reviewed artifact bindings enter the existing planner/R8 vector lane. |

The language selector supports predeclared controlled paraphrases and abstains outside those phrases. It does not extract arbitrary entities, temporal coordinates, parameters, or tools from unrestricted text. Exact counts, owner IDs, resolver IDs and temporal facts come from deterministic evaluation. The model cannot set tenant/principal, native resource grants, snapshot coverage, template version, release recipient or authority. A model failure or an ambiguous plan yields no fresh release ID; no semantic or LLM fallback is invoked. Direct pre-bound fresh execution stays available independently of model runtime.

The predefined read-only research workflow was selected using the real model and executed by the existing registry/R8 implementation in `model-tests/test_live_workflow_intent.py`. Arbitrary agent tool planning remains unqualified. Evidence synthesis is the bounded model candidate followed by deterministic verified findings; free-form generated prose is not released. The same internal candidate mechanism can assist text evidence review, but general-purpose summarization quality was not measured.

## 5. Embedding and adaptive retrieval compatibility

BGE cached weights SHA-256 `c7c1988aae201f80cf91a5dbbd5866409503b89dcaba877ca6dba7dd0a5167d7` (437,955,512 bytes) were verified for the measured snapshot. The R4 BGE adapter produced finite 768-dimensional vectors with L2 normalization (demo norm 1.0000000492). CPU-only Torch used float32 and two threads. The tokenizer counts special tokens at the 512-token limit, rejects overflow without silent truncation and uses the same raw document/query input convention.

`QualifiedChroma` creates a disposable collection with explicit embedding identity, revision, dimensions, normalization, input convention, context and cosine-distance metadata; existing collections require exact metadata compatibility. Untagged legacy collections and changed revision/context are refused. Migration requires authorized source-backed re-embedding and verified new publication followed by a controlled switch; the existing collection must remain available until that succeeds. Model identity/configuration comes from a trusted operator; automatic attestation of arbitrary substituted local BGE weights is not implemented.

`scoped_candidates` checks current scope before embedding, before reading and after reading. Existing `api/search.py:knowledge_scope` restricts candidate ranking by tenant, source instance, connector, repository, projection and native resource keys. Each hit's metadata is checked against the scope. The R8 lane accepts verified current text semantic lookup only, with no historical, graph, image, table or multi-hop capability claim. Reviewed payloads must match retrieved text, source instance, resource and projection revision; all source resources must belong to the current grant, and dependencies are authorized before admission. The vector lane derives the application principal from authenticated bearer credentials using the existing controlled `FreshQueryService._principal` resolver, binds it to the query and scope tenant, reloads the same principal and current grant before execution, rejects a different runtime authority, and wraps planner policy with identity and scope revalidation. The original publication review reproduced an ungranted R8 task borrowing a separate SQL user's grant, causing a private synthetic canary to reach mocked model transport. This principal-misbinding defect was corrected before publication. The final review also found that a caller's independently supplied R8 fence could become stale after retrieval. The application lane now carries its own authenticated source-grant fence. `intelligence/live_text.py:run_buffered_question` binds the planner only while composing that check into the caller's fence. A raw call to the frozen generic R8 `execute` entry using the unbound application lane is denied before retrieval. The composed check applies during retrieval, immediately before/after draft invocation, and at final handoff. Planner strategy costs/utilities are fixture estimates, not a measurement of optimal routing. Production source-to-artifact extraction and certification remain open.

| BGE pilot (existing synthetic 17-document / 12-query corpus) | Observed |
| --- | ---: |
| Load time | 16.584 s |
| First call | 374.4 ms, 15 tokens |
| Document batch | 1.507 s, 366 tokens |
| Warm median | 188.785 ms |
| Top-1 / recall@3 / precision@3 | 1.0 / 1.0 / 0.3333 |
| Failures | 0 |
| Process peak RSS | 890,732,544 bytes |
| Scope | Controlled fixture, one repeat |

The initial application fixture measured 12.285 s load, 191.931 ms scoped retrieval and 13 query tokens. The security requalification measured 12.533 s load and 168.264 ms scoped retrieval. The intermediate grant-fence run measured 12.899 s load and 171.421 ms scoped retrieval. The final acceptance with the frozen R8 implementation preserved measured 12.057 s load and 158.607 ms scoped retrieval, also with 13 query tokens. Its reviewed runbook ranked first, foreign tenant documents were excluded and the mismatched R8 principal was refused. The runs are retained in the JSON artifact. The pilot is small with known relevance and does not establish superiority over GraphRAG, lexical retrieval or adaptive alternatives. A matched corpus, relevance adjudication, identical authority/coverage, token/time/cost budgets and comparative confidence intervals are prerequisites to comparative claims.

## 6. Security and failure-injection evidence

| Risk | Mechanism and test evidence |
| --- | --- |
| Ambiguous plans, malformed JSON, wrong enum | Deterministic agreement and strict parser; `model-tests/test_qualified_local.py` tests wrong choices, duplicate keys and malformed outputs; actual ambiguous typed request withheld |
| Tenant/principal override and arbitrary tools | Authority-free selector output schema, trusted principal and bound catalog; extra tenant/authority/tool fields rejected, unknown injected plans never call model |
| Authentication and outage | Real login fixture, invalid bearer withheld; unreachable model withheld the language plan while direct deterministic fresh query claimed successfully |
| Injection within retrieved evidence | Actual retrieved README intentionally contains an instruction to say rev-99. Real Qwen draft executed, foreign canary absent from all observed model messages, R5 verified rev-7 and rev-99 absent from returned result |
| Fabricated value/citation | Synthetic malformed/bogus model output test confirms candidate cannot become R8 evidence |
| Tenant filtering | Real temporary Chroma tests filter before ranking, validate native keys, reject foreign tenant, and withdrawal prevents embedding |
| Principal misbinding | Same-tenant ungranted and cross-tenant R8 identities cannot borrow a granted SQL user. Mismatched principals and absent grants fail before embedding or model execution. The actual-model fixture includes an adversarial mislabeled artifact case. |
| Grant expiry and revocation at draft boundary | A missing or expired grant prevents lane admission. An independent stale caller policy cannot bypass the lane's authenticated grant check. The deterministic regression tests withdraw the publication after retrieval and before draft invocation (zero provider calls), during invocation (response withheld), and exercise a valid grant through successful handoff. |
| Revocation/version drift | Admission before/after selection, R8 resource/fence checks and live model digest/version checks; unit tests exercise revocation mid-call and runtime version drift |
| Excess context/consumption | R4 budget, tokenizer/bytes cap, schema output cap, no auto-repair in live draft, R8 nested usage lease; actual overflow and timeout rejected |
| Concurrency/cancellation | Actual two client requests returned expected distinct replies on serial server. Single-flight unit test rejects second overlapping call on same instance. Actual stream cancellation and recovery passed. |
| Unsupported retrieval claims | Qualified vector lane rejects visual, historical and multi-hop requests; index context and revision compatibility checked. |

No new HTTP route or public stream has been added. Both application paths are internal controlled adapters. Semantic authorization uses the authenticated application's current controlled grant plus R8 checks. The controlled model-input admission point is the last successful source-grant recheck immediately before invoking the model adapter. Withdrawal observed before that check prevents the call; withdrawal observed after admission prevents the returned result from passing the subsequent check or handoff. A revocation can still occur after that successful local check and before bytes reach the provider, or while an already admitted request is running. The check cannot retract already submitted bytes and is not an atomic provider-side admission or distributed release fence. There is no synchronized application-to-ledger model input fence or certified recipient-bound semantic release. The demonstration uses synthetic authorized data and controlled policy fixtures, not live enterprise ACL certification. Existing C-17 exact release and production gates are unchanged. A local model process is within the controlled trusted execution boundary; multi-host, shared-model multi-tenant isolation, arbitrary external side effects and production secret-bearing evidence remain unqualified.

## 7. Controlled application demonstration

`backend/tests/test_live_model_intelligence.py` uses real FastAPI login, isolated SQLite and Chroma, a controlled temporal ledger, effective-ACL certificate and actual local Qwen/BGE. The synthetic ownership request “Who owns synthetic service?” translated into `service_owners`, template version 1, `service_id=synthetic-service`. FreshQueryService prepared the exact result, its normal durable claim returned the fixture owner, and acknowledgment completed. The typed alternative, unknown question, invalid bearer and model-outage paths were explicitly bounded; the ambiguous and unauthorized requests produced no release. With model unavailable a direct typed fresh query still succeeded through the durable claim.

The semantic demonstration created a qualified canonical Chroma collection, indexed distinct tenant fixture publications, ranked the authorized reviewed runbook first and routed it into R8. The actual model received only the authorized evidence context; the reviewed R5 claim verified the expected revision despite injected text. Changing the model revision refused the index. The requalification additionally rejected the same-tenant principal without a grant before lane execution even when the supplied policy callback returned true and the artifact was relabeled to the ungranted identity. Final demonstration metrics are included in the JSON artifact. All semantic outputs remain internal, pending certified production authority and release integration.

## 8. Multimodal readiness

| Modality | Available integration | Remaining qualification |
| --- | --- | --- |
| Text | Actual Qwen text and schema, actual BGE, R5 reviewed text evidence | Workload-specific model accuracy and deployment certification |
| Tables | Existing R5 typed table operations, deterministic locators and provenance | Alen extraction output, schema, cell coordinates and authorized provenance certification |
| Diagrams | Existing R5 explicit structured diagram node/edge reasoning | Extracted typed graph with precise locators and lineage; no image-to-graph qualification |
| Images | Existing typed image evidence interfaces | No native Qwen visual capability; suitable local VLM must be qualified, with VRAM/RAM budget and authorization controls |
| OCR and extraction | Existing R5 typed source/derivative/root contracts | Alen extraction pipeline, page/region/cell/diagram locators, version and verified native resource bindings |

A 4 GiB GPU and 7.44 GiB system RAM impose practical capacity limits; no visual model was installed or measured in this milestone and none is marked supported. Before enabling extraction, Alen's source-backed artifacts must preserve canonical source instance/resource and immutable source revision, derivative and root references, modality-specific locators, extraction method/trust, temporal meaning and native authorization. R5 typed deterministic reasoning already exists independently of visual inference.

## 9. Regression and integrity

| Suite | Result |
| --- | --- |
| Combined research tests | 292 passed, 1 skipped in 66.38 s |
| Full backend including opt-in live exact and semantic tests | 201 passed, 2 skipped in 120.84 s |
| R8 integrated and revocation fixture comparisons | 28/28 and 12/12 matched |
| Strict fresh AT01 synthetic store / synthetic policy | 94/94 |
| Strict fresh AT01 real store / synthetic policy | 94/94 |
| Strict fresh AT01 synthetic store / real policy | 94/94 |
| Strict fresh AT01 real store / real policy | 94/94 |
| Strict fresh AT01 independent Oracle | 94/94 |

Research run includes R4 model tests (actual cached BGE and workflow intent), adaptive planner, reasoning, bounded agent, enterprise, R8 integration, durable fresh, strict AT01, integrity and policy/contract closure tests. Original R4 opt-in Ollama test skipped because its historical configuration lacks offline attestation; separate live qualified runner and tests executed actual Ollama. Backend skips are the two tests requiring explicitly configured disposable Neo4j. The backend suite emitted the existing FastAPI/Starlette httpx test-client deprecation warning. The first semantic test attempt exposed a missing test import, corrected before the full passing run. The qualified vector lane was subsequently hardened to declare only actual text semantic lookup capabilities, check context compatibility and match artifact source instance; the focused final regression passed (2 passed in 1.44 s, same existing warning). The actual-model end-to-end run preceded this narrower final capability check; its valid current-text lookup uses the same canonical source instance and context.

### Security remediation and final requalification (21 December)

| Suite | Result after principal-binding remediation |
| --- | --- |
| Focused retrieval/security tests | 2 passed in 1.46 s |
| Complete backend, including actual Qwen/BGE demonstrations and final retrieval hardening | 201 passed, 2 skipped in 124.64 s |
| Research regression, actual BGE and workflow selection | 288 passed, 5 skipped in 39.41 s |
| Strict AT01 with explicitly configured real store, policy and independent Oracle | 10 passed in 26.34 s, all five lanes at 94/94 |
| R8 integration and revocation comparisons | 28/28 and 12/12 matched |

The research run's four initially unconfigured AT01 lanes were rerun under strict mode with `at01_store_adapter:real_store`, `at01_policy_adapter:acquire` and the existing `tide-oracle/oracle_main.py`. They all passed; the strict run overlaps the synthetic lane and its contract tests, so the counts are reported separately. The historical unattested Ollama probe remains skipped. Both live backend demonstrations ran on the same isolated runtime and passed, including the security-mismatch assertion. The runtime digest and all six model blob hashes were reverified, the hardware and runtime matched the original qualification, and the disposable listener was stopped after testing. The original service on port 11434 returned its original digest, Q4_K_M and version 0.40.22.

### Final publication security acceptance (21 December)

The final review identified the independent caller-fence gap described above. The controlled application source lane now carries its own source-grant check with signed bearer authentication, current persisted role, tenant and principal, source publication, grant identity, expiry and native resource membership. The first implementation composed this check in the existing R8 entry, but the full research suite identified that file as a frozen, hash-verified research input. It was restored to SHA-256 `30046dec649cf294a266bbc36318edb907b8c0b7880153fe984db65a292bbe02`. The final implementation composes the check in the new `intelligence/live_text.py` entry through `GrantBoundLane`, whose default planner refuses execution outside the bound live entry. The existing R8 guard and handoff receive the composed fence, and existing research fixture lanes retain their original behavior. No public route or provider-side production release fence is introduced.

The focused suite passed all five tests in 5.85 s after the frozen-source restoration, including the original mismatch, missing/expired grant and the three parametrized model-boundary outcomes. The complete backend suite then passed 204 tests with two skips in 128.52 s, including live exact and semantic demonstrations; both Neo4j skips still require an explicitly configured disposable server. The actual model demonstration authenticated the semantic principal through the existing login endpoint and rejected the relabeled artifact. Controlled revocation tests use a recording provider and real SQLite/Chroma fixtures. Revocation after retrieval prevented model invocation even with a stale caller fence; during invocation the draft and final finding were withheld. With an unchanged grant, the verified finding completed normally. Directly calling the frozen R8 entry with the unbound application lane produced no retrieval, model call or response. The frozen-input integrity test passed independently in 0.08 s following restoration.

The complete `verify_team.py --all` run after the final change passed 752 research tests with five skips in 231.97 s, including the strict fresh AT01 matrix and frozen research integrity checks. Its separate independent Oracle suite passed 3,241 tests in 118.96 s. The five research skips are four opt-in disposable Neo4j projection cases and one historical unattested Ollama probe. The live qualified Qwen and BGE checks ran. All five strict AT01 lanes passed their 94 checkpoints apiece. The prior intermediate full run had 751 passes, five skips and one failure on the changed frozen R8 entry; the final run restored and verified the frozen hash without updating its manifest.

The independent Oracle, frozen AT01 fixtures, historical research results, all four provisional C-09 guards and baseline production gates are untouched. Strict fresh comparisons are fresh acceptance evidence only. No guarded reuse claim, no A4 experiment, no production A1 implementation, no unresolved P-14/P-17/A1-M0 decision changes.

## 10. Proposed commit inventory

Exactly eleven new files remain in the proposed publication. The source-grant fence is composed by the new live entry, preserving the frozen R8 source and every other tracked file. The separately maintained architecture audit is excluded.

| File | Purpose |
| --- | --- |
| `backend/services/live_intelligence_service.py` | Internal language to durable exact adapter |
| `backend/services/qualified_retrieval.py` | Versioned BGE/Chroma scope and R8 lane |
| `backend/tests/test_live_model_intelligence.py` | Opt-in actual-model controlled application demonstrations |
| `backend/tests/test_qualified_retrieval.py` | Temporary index compatibility, authority and capability rejection |
| `tide-research/benchmarks/models/live_qualification.py` | Reproducible measurement runner |
| `tide-research/benchmarks/models/results/r4-r8-live-qualification.json` | Sanitized measured evidence |
| `tide-research/docs/research/live-model-intelligence-qualification.md` | This report |
| `tide-research/intelligence/live_text.py` | Controlled planning and R8 draft entry |
| `tide-research/model-tests/test_live_workflow_intent.py` | Opt-in real model bounded workflow selection |
| `tide-research/model-tests/test_qualified_local.py` | Qualification and adversarial contract tests |
| `tide-research/model_runtime/live_local.py` | Measured text capability/runtime adapter |

The disposable Ollama listener was stopped and its temporary model copy (1,359,300,865 bytes) removed. The original installed service digest was reverified after cleanup. Ignored local test databases, indices and measurement logs remain available for audit and are excluded from the inventory. The report and measurement artifact contain synthetic data and public model identity hashes only.

## 11. Recommended next milestone and decisions

| Milestone | Decision | Acceptance gate |
| --- | --- | --- |
| Publish this controlled qualification | GO | Verified eleven-file inventory, completed security and regression checks, and explicit conditional publication authorization |
| Internal controlled application intelligence | GO for design and next approved implementation | Trusted catalog and source bindings, model input preauthorization, coordinated revocation, deterministic answer verification and recipient-bound release for each path; exercise failure, concurrency and recovery |
| Production/public exact and semantic model delivery | NO-GO | Live enterprise ACL certification, durable input and output fencing, fail-closed app/ledger synchronization, immutable runtime deployment and authorized dispatch tests |
| General NL planning and autonomous workflows | NO-GO | Expand typed catalog/validation only with measured ambiguity, injection and abstention evaluation, approved read-only tool grants, lease and evidence verification |
| Multimodal model/extraction | NO-GO for native visual inference | Reviewed Alen extraction contract and known-source acceptance corpus; local compatible model and performance qualification |
| Matched adaptive retrieval experiments | GO for experimental design | Fixed datasets, comparators, authorized candidate scope and equivalent budgets; report quality, latency, resource variation and abstention |
| Production A1, guarded reuse, A4 | NO-GO in this milestone | Team contract closure and separate approved acceptance milestone |

The pre-publication remote check on 21 December returned the durable fresh branch at the baseline SHA and no published live-model branch. Final acceptance supports publication to the feature branch only. Controlled unified adaptive integration may proceed after its published baseline is verified and the next milestone is authorized. Production evidence delivery, provider-side authorization certification, production A1, guarded reuse and A4 remain outside this acceptance.
