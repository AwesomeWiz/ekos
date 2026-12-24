# Conversational intelligence qualification

24 December 2026. Controlled engineering milestone on feature/abhishikth-phase2-intelligence-consolidation, parent cba5c77d64f338ef272a6f15b5e5566ca494149b. Existing accepted changes are preserved. The original working snapshot was archived before tuning.

## Consolidation checkpoint

The ignored local archive .pytest_cache/phase2-consolidation-checkpoint-2026-12-24.zip contains a binary-safe consolidated patch, full copies of the 29 accepted modified/new files, and a per-file SHA-256 manifest. Archive SHA-256 is 3aa23285cd16ee2a4e0dae5ea578df1ac8805b574dd64c4a64aaa04122794841. ZIP CRC and every archived file digest were checked. Secrets, databases, model data, guide files and separately maintained untracked documents are excluded. The full snapshot can be unpacked into a scratch checkout at the stated parent for recovery; consolidation.patch represents tracked changes, and snapshot/ also preserves untracked accepted additions. The archive is neither staged nor published.

## Application qualification

The real FastAPI route is exercised under authenticated isolated SQL and Chroma fixtures. Tests cover a compound author/committer question, exact native citation, local-context follow-up, multi-source excerpts, historical refusal and ambiguity. Separate tests cover grant expiry, revocation, publication replacement, account change, tenant change and a hidden duplicate. The frontend tests use mocked transport to verify the same request/response shape, including source links and previous user question only. No live provider or production browser rollout occurred.

The new experimental app path supports GitHub only, with exact title/acronym and a bounded set of field prompts plus extractive documentation. Resolver candidates are automatically derived from authorized source metadata; previous prebound R5 fixture bindings are not used. The frontend handles plain paragraph text, the documentation excerpt heading and safe claim citation links using the existing URL validator. It does not implement a general Markdown interpreter or a new history store.

The design uses complete bounded scoped retrieval for ambiguity checks. No database, role rule, grant logic, phase 1 default model, protected TIDE package, independent Oracle or frozen evaluator fixture was changed in this increment. The supported output is neither certified temporal fact nor a guarded release payload.

## Isolated local model observations

A disposable Ollama 0.40.25 process on loopback port 11439 ran cloud disabled with one model slot, two CPU threads, zero GPU layers, 2048 context, temperature zero, thinking disabled, and the installed Qwen3:1.7b Q4_K_M digest 8f68893c685c3ddff2aa3fffce2aa60a30bb2da65ca488b61fff134a4d1730e7. Initial readiness timed out during GPU discovery. Retry disabled GPU visibility and used bounded readiness polling. The exact model was verified before requests and the disposable listener stopped afterward. No model download or remote evidence dispatch occurred.

| Probe | Result | Completion time |
|---|---|---:|
| Structured reload | Correct pair and valid schema, 71 input / 21 output tokens | 10.750 s |
| Structured warm | Correct pair and valid schema, 71 input / 21 output tokens | 3.610 s |
| Explanation reload | Incomplete at 96 output tokens | 18.734 s |
| Explanation warm | Incomplete at 96 output tokens | 11.687 s |
| Short output control | Incomplete at 2 output tokens | 0.313 s |
| Pre-cancel | Cancelled without provider dispatch | 0 s |
| One-sentence explanation | Correct trigger, action and source, 73 input / 25 output tokens | 9.687 s |
| 256-token explanation retry | Idle timeout, no output released | 30.063 s |

The one completed free-form answer was checked against its literal evidence. The incomplete and timed-out requests produced no accepted claim, leaving too little completed output to estimate unsupported claim frequency. Buffered completion metrics do not measure first-token latency. The model advertised chat, text, stream and structured; streaming was not newly qualified in this probe. The one-sentence retry changed prompt and cap together, so it does not isolate their effects. These measurements support constrained selection research. They do not qualify unrestricted generation.

Reproduce against a user-authorized disposable loopback service with cloud disabled and the model already installed:

```powershell
python -m benchmarks.conversation.model_v2 --port 11439 --runtime 0.40.25 --digest 8f68893c685c3ddff2aa3fffce2aa60a30bb2da65ca488b61fff134a4d1730e7 --isolated-no-cloud --output benchmarks/conversation/results/v2-model.json
python -m benchmarks.conversation.model_v2 --port 11439 --runtime 0.40.25 --digest 8f68893c685c3ddff2aa3fffce2aa60a30bb2da65ca488b61fff134a4d1730e7 --isolated-no-cloud --extended --output benchmarks/conversation/results/v2-model-extended.json
```

## Engineering decisions

| Capability | Verdict |
|---|---|
| Exact GitHub metadata and cited extraction in isolated authenticated flag | GO controlled |
| Simple follow-ups with current publication and grant | GO controlled |
| Generalized entity/semantic resolution, analytical explanation and conversational memory | NO-GO release |
| Measured BGE and lexical/hybrid comparison on bounded corpus | GO research |
| Local structured output under tested synthetic scope | GO research |
| Public generation, unbounded graph/agent expansion or native production temporal delivery | NO-GO |
| Certified provider-backed ACL, source-qualified coverage rollout, guarded A3/A4 and remote inference | NO-GO |

Next, have a teammate author a blinded set of cross-source entity, reasoning and authorization cases with real graph baselines. Develop a trusted, authorized alias and relationship catalog at the existing R2/R8 boundary. Measure like-for-like retrieval and grounded generation under matched budgets. Keep publication, derivative authorization and guarded delivery gated pending shared decisions.

## Implementation and result inventory for this increment

| Area | Paths |
|---|---|
| Backend | backend/api/chat.py, backend/config/settings.py, backend/schemas/chat.py, backend/services/controlled_conversation.py, backend/tests/test_controlled_conversation.py |
| Frontend | frontend/src/services/api.ts, frontend/src/hooks/useChat.tsx, frontend/src/pages/ChatPage.tsx, frontend/src/semanticSearch.test.tsx |
| Research | tide-research/intelligence/entity_conversation.py, tide-research/integration-tests/test_entity_conversation.py |
| Benchmark runners | tide-research/benchmarks/conversation/corpus_v2.py, evaluate_v2.py, model_v2.py, browser_smoke.py in the same directory |
| Frozen inputs | tide-research/benchmarks/conversation/corpus-v2/{manifest,scenarios,expectations}.json |
| Evaluation artifacts | tide-research/benchmarks/conversation/results/v2-{dev,comparative,model,model-extended}.json |
| Documentation | tide-research/docs/research/{entity-aware-conversational-intelligence,conversational-continuity-contract,conversational-intelligence-qualification,conversational-benchmark-methodology-v2}.md |

Prior consolidation files remain in the archive and in the worktree. The sole accepted snapshot path edited by this increment is backend/api/chat.py, where only the flag dispatch and settings import were added. No files are staged.

## Regression commands and results

Run serially with CPython 3.12.14, installed site-packages, offline BGE configuration and distinct scratch data. For backend tests set POSTGRES_URL=sqlite:///:memory:, AEKOS_CONTROLLED_CONVERSATION=false (test fixtures explicitly enable it), HF_HUB_OFFLINE=1 and tide-research on PYTHONPATH.

| Directory | Command | Result |
|---|---|---|
| backend | python -m pytest -q -rs --tb=short -p no:cacheprovider --basetemp <unique-temp> tests | 228 passed, 5 skipped in 212.75 s; one Starlette TestClient deprecation warning |
| frontend | npm.cmd run test | 59 passed, 2 skipped, 7 files passed and 1 skipped |
| frontend | npm.cmd run build | Passed TypeScript checking and Vite build |
| tide-research | python verify_team.py --all | 827 passed, 7 skipped in 257.51 s; independent Oracle 3241 passed in 172.57 s; strict fresh AT01 470/470 across five lanes |

Backend skips are the opt-in live adaptive stack, qualified local runtime, cached BGE adapter and two disposable Neo4j tests. Research skips are four disposable Neo4j and three opt-in runtime tests. The separate v2 BGE, model and browser experiments do not count as those skipped suites. The first focused backend test run exposed an invalid synthetic fixture using two account aliases on one provider ID. The fixture now uses a distinct ID, preserving the canonical guard and the test expectations. No intermittent timing-budget regression occurred in the serial run.

Working-tree inspection and the checkpoint manifest verified all prior accepted artifacts. Only the above changes are uncommitted. No demo grant was renewed and the protected code and frozen expectations were excluded from modification.

### Disposable browser smoke

The production frontend code and actual FastAPI application passed a headless Chromium flow over two temporary loopback listeners. The fixture Developer signed in with a random password in an isolated SQLite database. The browser rendered the author answer with one linked synthetic commit, resolved “Who committed that?” with one current citation, then returned the missing-evidence message with zero sources after withdrawing the fixture grant. The fixture URL is not an external commit validation. Both listeners stopped on completion.

The first launch exposed a Python 3.13 Greenlet in the reused Playwright tooling; a CPython 3.12 wheel was installed only into an ignored test cache. The next run exposed the email validator rejecting the .test fixture login. A fixture address in example.com resolved the issue with no authentication changes. Reproduce using the project Python and a matching Playwright/Chromium installation:

```powershell
python -m benchmarks.conversation.browser_smoke --output benchmarks/conversation/results/v2-browser.json
```

An optional --executable path specifies an already installed headless Chromium. Use a new result path on repeats. The browser result extends the inventory by the JSON file above. No demonstration browser profile or credentials were used.
