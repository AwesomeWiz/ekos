# Master Task 1 engineering report

24 December 2026. Local, uncommitted and controlled. No independent sign-off, CI run or production approval. Start with [architecture](unified-knowledge-execution-architecture-v3.md), [interfaces and examples](knowledge-execution-contracts.md), [evaluation](v3-research-evaluation.md), [handover and Task 2 prerequisites](v3-integration-handover.md) and [execution ledger](v3-progress-ledger.md).

## Baseline and scope

D:\PROJECTS\EKOS on feature/abhishikth-phase2-intelligence-consolidation at cba5c77d64f338ef272a6f15b5e5566ca494149b. The same commit underlies the separate guide worktree. Fetched origin without merging. Relevant team refs are unchanged from the consolidation map, including integration 6fbac888da671e3535b29e716212ff568d08255a. Archive and recovery details are in the ledger. Baseline v1 uses fixture-selected claims. V2 automatically resolves names, with 180/180 full-catalog matches on repeated scenario families. Neither result licenses a general performance claim. The V3 challenge uses a separate frozen dataset.

| WP | Evidence and decision |
|---|---|
| 0 | GO for local continuation. Checked HEAD, worktrees, pre-existing diff, references, archive integrity and protected inventory. |
| 1 | GO for the documented application-level execution contract. No change to A1 compilation. |
| 2 | GO for controlled Record interchange and typed state distinctions. NO-GO for physical multimodal or certified temporal conversion. |
| 3 | GO for exact and explicit aliases and conservative clarification. Lexical shortlist supports diagnostics only. NO-GO for automatic fuzzy identity selection. |
| 4 | GO for registered deterministic four-stage plans, typed named joins, counts, integer values, comparisons, one- or two-edge fixture paths and extracts. NO-GO for arbitrary generated plans. |
| 5 | GO for heuristic cost ranking and bounded observed latency input. Calibration and adaptive benefit remain unproven. |
| 6 | GO for bounded staged computation with full eligible catalogs. NO-GO for incomplete top-k as an exact answer domain or claims of cheaper upstream reads. |
| 7 | GO for per-request proof alternatives, affected sets, arithmetic and quotation checks. NO-GO for persisted reuse, unverified generated claims or atomic invalidation. |
| 8 | GO for a previous user subject hint, deterministic facts, joint citations and partial document quotes. Broader anaphora, causal explanation and chronology remain unsupported. |
| 9 | GO for authenticated application tests with a synthetic port. NO-GO for enabling a real provider, normal production chat or release. |
| 10 | GO for pinned synthetic structured inference and local batch embeddings. NO-GO for general free-form completion or remote dispatch. |
| 11 | GO for reproducibility and reviewer handoff. NO-GO for superiority or novelty claims. |
| 12 | GO for the controlled regression scope. Backend 229 passed, 5 skipped. Frontend 60 passed, 2 skipped, build passed. Research 837 passed, 7 skipped including strict fresh 470/470 among passes. Independent Oracle 3,241 passed. See ledger for commands, retries and scope. |

## Application and security findings

Actual FastAPI TestClient requests reached the normal authenticated /api/chat entry point against isolated SQLite users, with development request admission intact. A separate synthetic snapshot provider bound one principal and organization. With no provider or a foreign reader, there was no evidence. Two named values produced 11 ms and two sources. Metadata and a fresh follow-up returned distinct author and committer. Mid-turn withdrawal suppressed the response. Production denied at the unchanged HTTP 503 knowledge guard. The frontend React test resolved two separate source links. No new live browser, real repository, provider ACL, graph server or end-to-end network delivery qualification is implied.

There is no provider registration outside tests. Existing V2 flags and source grants cannot supply a V3 snapshot. A provider must guarantee eligible inputs before resolution and validate every contributor. The application enforces stable tuple equality across calls, with no lock covering delivery. Previously delivered history cannot be withdrawn by this mechanism. Previous text is an untrusted hint resolved afresh with no session-wide entity state. Current API detail settings are supported. The UI displays a restricted heading and citation syntax. A general Markdown processor and new depth picker were not introduced.

## Local model qualification

The frozen six synthetic probes in model_v2.py used the unchanged R4 LocalTextAdapter with CPU, two threads, zero GPU layers, 2,048 context, seed 7, thinking off and Q4_K_M Qwen3:1.7b. Ollama 0.40.25 returned digest 8f68893c685c3ddff2aa3fffce2aa60a30bb2da65ca488b61fff134a4d1730e7. Two earlier isolated results record missing_model with no generation. Two shorter startup diagnostics also timed out. Extended readiness exposed the Vulkan discovery watchdog at about 92 seconds. CPU discovery then succeeded with 7.4 GiB total and 2.4 GiB available. This delay precedes the per-request metrics. The original service stayed on its original port, no remaining experimental listeners were found.

| Probe | Wall s | Load s | Decode s | Prompt / generated tokens | Outcome |
|---|---:|---:|---:|---|---|
| Structured reload |12.234|5.714|2.883|71 / 21|Correct value and source|
| Structured warm |4.500|0.009|2.824|71 / 21|Correct value and source|
| Explanation reload |20.781|5.327|11.947|70 / 96|Incomplete|
| Explanation warm |13.688|0.010|11.967|70 / 96|Incomplete|
| Short cap |0.328|0.007|0.128|70 / 2|Incomplete|
| Pre-cancelled |0|—|—|No dispatch|Cancelled|

Structured throughput was about 7.28 and 7.44 decoded tokens/s. Wall time measures the complete buffered adapter operation. TTFT was unavailable. Device discovery failure is separate from inference timeout. Earlier v2-model-extended.json recorded the 30.063 s longer-explanation timeout. No live user prompt or enterprise evidence was supplied. Synthetic probe timings overlap local regression work. These single samples do not estimate tail latency. There is no chat answer cache.

## Exact V3 inventory relative to the checkpoint

Five existing files changed.

- backend/api/chat.py
- backend/config/settings.py
- frontend/src/pages/ChatPage.tsx
- frontend/src/semanticSearch.test.tsx
- tide-research/intelligence/entity_conversation.py

Twenty-three new files.

- backend/services/knowledge_chat.py
- backend/tests/test_knowledge_chat.py
- tide-research/intelligence/knowledge.py
- tide-research/intelligence/knowledge_plan.py
- tide-research/intelligence/knowledge_execution.py
- tide-research/integration-tests/test_knowledge_v3.py
- tide-research/benchmarks/conversation/freeze_v3.py
- tide-research/benchmarks/conversation/evaluate_v3.py
- tide-research/benchmarks/conversation/audit_v3.py
- tide-research/benchmarks/conversation/corpus-v3/questions.json
- tide-research/benchmarks/conversation/corpus-v3/labels.json
- tide-research/benchmarks/conversation/corpus-v3/manifest.json
- tide-research/benchmarks/conversation/results/v3-local.json
- tide-research/benchmarks/conversation/results/v3-local-ready.json
- tide-research/benchmarks/conversation/results/v3-local-qualified.json
- tide-research/benchmarks/conversation/results/v3-comparative.json
- tide-research/benchmarks/conversation/results/v3-audit.json
- tide-research/docs/research/unified-knowledge-execution-architecture-v3.md
- tide-research/docs/research/knowledge-execution-contracts.md
- tide-research/docs/research/v3-research-evaluation.md
- tide-research/docs/research/v3-integration-handover.md
- tide-research/docs/research/v3-progress-ledger.md
- tide-research/docs/research/v3-implementation-and-qualification.md

Remaining pre-existing changes are preserved outside this delta. No index entries, migrations, grants, model weights or database files are part of this inventory.
