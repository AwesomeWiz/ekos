# Phase 2 intelligence consolidation

23 December 2026. Working branch: feature/abhishikth-phase2-intelligence-consolidation. Parent cba5c77d64f338ef272a6f15b5e5566ca494149b, the published multimodal foundation CI dependency correction. The chain includes canonical identity (5db9798), durable fresh (e491d98), live models (517d182), adaptive integration (8e13698), and multimodal (b17bcc1). Choosing the tip of this chain preserves the qualified interfaces and regression baseline. No teammate branch was merged.

## Repository audit

Fetched origin on 23 December and verified the following heads. All local branches and both worktrees were inspected via branch/status/worktree enumeration. The main checkout already contained three unrelated untracked documents (GUIDE-REVIEW-DELIVERABLES.md, HANDOVER-abhishikth-frontend.md, and tide-research/docs/phase2-architecture-readiness-audit-2026-12-20.md). They remain untouched. The guide remains on feature/phase2-guide-demonstration at cba5c77 with its existing uncommitted files. Expired grants and service databases were not used for experiments.

| Ref | SHA | Role |
|---|---|---|
| origin/main | 8bf84f9d887808e2a3824e33fcc71ffb70ecd69b | Phase 1 and specifications |
| origin/phase-2-integration | 6fbac888da671e3535b29e716212ff568d08255a | Shared provisional contracts and D4.3 |
| origin/abhishikth-phase-2 | bedaa516ccafba82da81fdf4261acfa72d186566 | Earlier R8 |
| origin/feature/abhishikth-canonical-source-identity | 5db9798f76c13863cc8790417384bfebe8da1b0e | Canonical identity |
| origin/feature/abhishikth-durable-fresh-integration | e491d9851e76bbeebb71cf2b910f063789f9d96a | Controlled exact release |
| origin/feature/abhishikth-live-model-intelligence | 517d18293b951fdf7889d5f446f712f569796647 | Local model and grant fence |
| origin/feature/abhishikth-unified-adaptive-intelligence | 8e13698dc499ea1ee6c157ed16814bd11c08a685 | R2/R4/R5/R6 composition |
| origin/feature/abhishikth-multimodal-intelligence | cba5c77d64f338ef272a6f15b5e5566ca494149b | Controlled multimodal + CI |
| origin/phase-2-arnold | 551eeb38844446c53b4a90ba52b356f5d42e0a09 | C-17, ingestion and identity |
| origin/feature/arnold-document-extraction | b53dda861addd69ba95ba8a9bae6f2188396bb72 | PDF/document evidence prototype |
| origin/feature/arnold-diagram-geometry | 4a45e1624f8b9f467373298aa8a5179b4220b4b2 | Primitive geometry qualification |
| origin/feature/arnold-contract-temporal-integration | d23e97a98b4dda9fb4b55f9a4efa1b42e4b07de2 | Source-qualified coverage prototype |
| origin/antony-phase-2 | c9b6117af5ead71fd25396830b5bacd7dc4cea60 | Provider ACL and C-17 review |
| origin/feature/alen-production-a1 | 32b7b686864a2c889c3bd6d6a91c9eaa1511cb09 | A1-M0 r2 review package |
| origin/feature/alen-independent-tide-oracle | 74378ffb45f91ba9e4a52a88b96526e906f4d46f | Independent Oracle |
| origin/alen-phase-2 | 01c79be002482911584753aad4b7839f8724b19b | Specifications |

The other inspected remote heads are Phase 1 connector, backend and milestone branches (origin/backend, origin/feature/connectors-alen, origin/feature/github-connector-alen, origin/50-percent-arnold, origin/fifty-percent and origin/thirty-percent). Local main, fifty-percent, thirty-percent and prior intelligence branches were preserved. The local fifty-percent ref is one commit behind origin. See the dependency map for component ownership and the exact files reviewed.

## Guide change classification

| File or component | Disposition |
|---|---|
| GitHub connector normalization, indexing_service | Reusable. Preserve provider roles and dates using existing canonical projection hashing. Preserve numeric author and committer IDs in index metadata. |
| api/chat.py structured evidence and source refs | Reusable with limits. Carry independent JSON records through existing authorized retrieval. |
| guide commit_focus exact token matching, enum output | Experimental. Reject direct port: failed synonyms and mistakenly matched related queries before the conservative guard. Use typed binding and R5 verification in controlled lane. |
| llm/ollama_service.py temperature/choices and test_ollama_service.py | Experimental. Retain published service defaults pending controlled model comparison. |
| test_github_evidence.py and test_chat.py | Reuse evidence and serialization regressions with additional publication and repeated-ingestion tests. |
| frontend ChatInput, ConnectedSources, SuggestedQuestions, EntityDetails, GraphToolbar, AppShell, AppSidebar, ChatPage, HomePage, KnowledgeGraphPage, LoginPage, services/api, styles.css and semanticSearch.test.tsx | Presentation and UX changes preserved for separate review. No frontend consolidation in this increment. |
| frontend package.json/package-lock.json | Temporary dependency delta requires independent reproducible frontend review. |
| guide directory, viewer, startup overrides and local grants | Demonstration-specific. Keep isolated. |

## Capability status

| Capability | State | Verdict |
|---|---|---|
| Source identity and projection-bound GitHub metadata | Existing canonical schema, enriched metadata and regression tests | GO controlled engineering |
| Public Phase 1 chat | Structured evidence envelope with existing authority checks; unverified prose and fixed retrieval remain | GO existing controlled use only |
| R2/R5 verified conversational turns | Internal typed research foundation over existing planner and verifier | GO controlled fixtures |
| General language-to-typed binding and conversational history | Requires trusted entity catalog, clarification, rebinding and evaluation | NO-GO public |
| Exact four B0 templates and C-17 | Existing controlled fresh service and independent oracle baseline | GO controlled; production gates remain |
| Production A1, guarded A3 and A4 | Unresolved shared contracts | NO-GO |
| Physical document and geometry extraction | Separate Arnold branches; controlled consumer on baseline | NO-GO full integration |
| Provider-backed enterprise authorization | Controlled Antony pilot, certification incomplete | NO-GO production |
| Local model | Synthetic qualification and existing measured R4 ports | GO synthetic only |
| Distributed inference | Approved TLS and trusted node qualification missing | NO-GO |

See [architecture](conversational-intelligence-architecture.md), [dependency map](phase2-integration-dependency-map.md) and [evaluation](conversational-evaluation-methodology.md). All decisions in this increment conserve the independent Oracle, frozen fixtures, historical measurements and four provisional C-09 guards. The user has requested engineering progress without committing or publishing.

## Verification on the new branch

Run from the backend directory using the local CPython 3.12.14 interpreter and pre-existing .venv site-packages plus tide-research on PYTHONPATH. Set POSTGRES_URL=sqlite:///:memory:, HF_HUB_OFFLINE=1, and a unique temporary pytest basetemp. No demo or production data is involved.

```powershell
python -m pytest -q -rs --tb=short -p no:cacheprovider --basetemp <unique-temp> tests
```

Final serial backend run: **221 passed, 5 skipped**, 198.37 s, one existing Starlette TestClient deprecation warning. Skips: explicit live adaptive stack (1), isolated qualified model (1), explicit cached BGE live test (1), disposable Neo4j (2). Earlier full run exposed three serialization assertions expecting the old textual context separator; assertions now verify the same source values in JSON, with the original answer/permission expectations retained. A concurrent run had one existing multimodal timing-budget failure (219 passed, 5 skipped); the final serial rerun passed that test without a timeout or assertion change. The two focused evidence tests passed separately and are included in the final backend count.

From tide-research: python verify_team.py --all passed 822 tests with 7 skips (four disposable Neo4j and three opt-in model tests), and 3241 independent Oracle tests passed. The runner configures strict real-store, real-policy and independent Oracle adapters and the 94 frozen checkpoints across five lanes, so all 470 fresh comparisons passed. Those are not guarded acceptance. The final new controlled conversation suite (three tests) was run separately after adding and refining it, and passed. Do not add overlapping sub-suite counts.

The audit confirmed no tracked diff to tide-oracle, frozen test fixtures, tide exact evaluators, ledger migrations, production source_access, FreshQueryService or existing adaptive_intelligence.py. Four C-09 guards remain unchanged; the prior untracked architecture audit SHA-256 is f12547c2004a0d919b4101cfca780a7b89883aa5661a8629b68a8190285409dc. No tracked historical result was modified. The review branch is uncommitted and has no hosted CI result of its own.

## Modified inventory

- backend/api/chat.py
- backend/connectors/github/connector.py
- backend/services/indexing_service.py
- backend/tests/test_chat.py
- backend/tests/test_github_evidence.py
- tide-research/intelligence/conversation.py
- tide-research/integration-tests/test_conversation.py
- tide-research/benchmarks/conversation/__init__.py
- tide-research/benchmarks/conversation/__main__.py
- tide-research/benchmarks/conversation/local_probe.py
- tide-research/benchmarks/conversation/results/controlled-v1.json
- tide-research/benchmarks/conversation/results/local-text-probe.json
- tide-research/benchmarks/conversation/results/local-text-retry.json
- tide-research/benchmarks/conversation/results/r5-heldout.json
- tide-research/benchmarks/adaptive/consolidation-measured/{cases.jsonl,failures.jsonl,manifest.json,summary.json,summary.md}
- tide-research/benchmarks/adaptive/consolidation-simulated/{cases.jsonl,failures.jsonl,labels.jsonl,manifest.json,summary.json,summary.md}
- tide-research/docs/research/phase2-intelligence-consolidation.md
- tide-research/docs/research/conversational-intelligence-architecture.md
- tide-research/docs/research/phase2-integration-dependency-map.md
- tide-research/docs/research/conversational-evaluation-methodology.md

The benchmark manifests and raw cases are generated from controlled corpora and contain no live enterprise sources. No changes staged.

## Next milestones

1. Independent text and entity binding experiments on a blinded authorized corpus. Compare real BGE, lexical, graph and adaptive against the same qrels. Continue controlled research GO.
2. Implement trusted per-turn entity references and clarify ambiguous bindings in the existing R2/R8 lane. Measure verified constrained rendering against local structured output. Production public chat route migration waits on the joint source authorization and release contract.
3. Ratify cross-team coverage, authority and canonical keys. Integrate compatible ledger updates and C-17 with multi-source adversarial tests. NO-GO until signed contracts.
4. Integrate the actual document reader, geometry authorization mapping, scoped extraction and multimodal verification. NO-GO production until real reader and derivative tests.
5. Production A1 and guarded A3 only after r2 decisions and independent acceptance. A4 experimental evaluation follows. NO-GO implementation until those conditions.
6. Remote synthetic qualification after TLS infrastructure and trust sign-off. Independent application evidence authorization plus recipient-bound dispatch is a later gate.

Unchanged frontend baseline: npm.cmd run test returned 58 passed / 2 skipped (7 files passed, 1 skipped), npm.cmd run build passed (TypeScript and Vite). This tests the engineering baseline frontend, not the guide UI. No tracked frontend change was needed.
