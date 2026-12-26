# V3 application productization · controlled acceptance

Historical checkpoint from 24 December 2026. See [final acceptance](../../../docs/productization-handover.md) for the publication inventory and later attachment changes. **GO for local review with controlled inputs. NO-GO for public deployment, certified enterprise delivery or persistent library publication.** No productization commit, push or merge. The productization checkout is a separate Git worktree named productization inside the original repository directory. Run Git commands inside that checkout. Do not add the nested worktree from the parent.

## Baseline and progress ledger

Verified origin https://github.com/AwesomeWiz/ekos.git. The consolidation branch feature/abhishikth-phase2-intelligence-consolidation and local productization parent both point to 0244412799e7ae0f036c8c2f4057f90ce82ec5f8. [GitHub Actions 51607978669](https://github.com/AwesomeWiz/ekos/actions/runs/51607978669) completed successfully on this SHA. The three preceding integration commits were 5964c4ca6aa33580e26bd3027ff761a6adb39be6, 93cedfcc6969dace777682517b927f429896417a and cc0fd43e6482bc0081e0d796acf4cb8dff3e5076. Remote default HEAD was 8bf84f9d887808e2a3824e33fcc71ffb70ecd69b. The new branch feature/abhishikth-phase2-productization has no published build.

Remote observations included feature/alen-production-a1 at 32b7b686864a2c889c3bd6d6a91c9eaa1511cb09, antony-phase-2 at c9b6117af5ead71fd25396830b5bacd7dc4cea60, feature/arnold-diagram-geometry at 4a45e1624f8b9f467373298aa8a5179b4220b4b2 and the temporal integration pin d23e97a98b4dda9fb4b55f9a4efa1b42e4b07de2. No branch was merged. The separate provider checkout retains its Slack changes, qualification directory, guide deliverables, UI handover and architecture audit. The old guide worktree and expired grants were untouched.

1. Inspected App, layouts, hooks, APIs, permissions, V3 handover and source publication checks. Captured the original UI with disposable authenticated data. The original shell had collapsible panels, a functional user manager, chat history and graph navigation. Copy, attachment processing, authorized suggestions and a library route were missing. The context panel followed only the last turn.
2. Implemented the gated routes, local inspection worker, application views, navigation, response controls, graph filters and typography. Kept existing compiler, authority, deployment defaults and test expectations for research unchanged.
3. Reproduced desktop panels covering mobile content after a resize. Corrected the responsive state and graph spacing. Removed an invalid Retry action on discarded file turns. Rechecked the key workflows with authenticated Chrome.

## Work packages and admission

| WP | Delivered and verified scope | Decision |
| --- | --- | --- |
| 0 | Dedicated clean parent and isolated browser fixture. Existing research docs include v3-final-integration-handover.md and v3-task3-qualification.md. | GO |
| 1 | Package-hosted variable Source Serif 4 and DM Sans, preserved palette, original compact logo, fewer subtitles. Checked computed heading family, actual loaded font face and three logo images. | GO |
| 2 | Network icon, admin and library navigation, history navigation (search subsequently removed), keyboard focus and resize-aware rails. Role checks also run on the server. | GO controlled |
| 3 | Tab history by organization and account, rename, confirmation, selected-turn clipboard, retry, stop waiting, safe GFM, supported citation links. Model Markdown images and arbitrary model links are inert. No server cancellation or durable history. | GO limited |
| 4 | Debounced @ lookup over eligible GitHub aliases, title fragments, acronyms and typo scoring. Keyboard selection inserts wording. No global index or hard binding. | GO controlled |
| 5 | Private request-local TXT, MD, CSV and pinned PDF extraction. File selection, removal, drop, paste, errors and retry. Returns matching text and locators. No OCR, image semantics, Office, standalone geometry reasoning, retained files or numerical answer synthesis. | GO controlled excerpts |
| 6 | Common labels use available title, repository, type, state, author and localized date. Technical details show available SHA, dates, revision and locator. Other providers depend on supplied metadata. | GO limited |
| 7 | Existing pan, zoom, type and hop controls plus fit, relationship filter, typo matching, directional inspector, identifier copy and bounded sample disclosure. Original GitHub links require a full SHA and an explicit matching repository edge. No additional graph reads. | GO controlled sample |
| 8 | Answer-specific context, excerpts and inline citation behavior. Controlled citations distinguished from retrieved context. No inferred related items. | GO limited |
| 9 | Scoped registration, name edits, removal, test and sync actions. Indexing errors take precedence. No real synchronization performed. Credential vault, historical jobs and durable counts absent. | GO controlled management only |
| 10 | Administrator validates files, filters inspection receipts and sees unpublished status. No persistent registry, shared upload, replacement, access assignment or withdrawal. | GO inspection / NO-GO publishing |
| 11 | Actual organization user and role pages, permissions, recorded connector status, SQL health and model configuration. No audit, worker, model readiness or job history contract. | GO limited |
| 12 | Account, sign-in, expiry handling, sign-out cleanup and in-memory answer length preference. Profile edits, SSO and MFA unavailable. | GO limited |
| 13 | Error boundary, file and network feedback, reduced motion, responsive checks and focus. No formal accessibility certification. | GO controlled |
| 14 | Build, limits and operating guide. Startup still uses create_all. No production migration or recovery rehearsal. | NO-GO deployment |
| 15 | Authenticated controlled acceptance below. Live enterprise and independent acceptance outstanding. | GO controlled only |

[Application guide and startup](../../../docs/application-workspace.md) · [API and owner-specific integration requests](v3-application-integration-handover.md)

## Security and limitations

Bearer authentication, existing organization checks, no-store middleware, development admission and source revalidation remain in place. There is no new cookie authentication. Restrict CORS to the approved UI. The client rejects unsupported files, and the server independently checks body size, content, duplicate files and resource budgets. A subprocess timeout is not a hostile-file sandbox. The client keeps ordinary released history and tokens in session storage, so XSS prevention and trusted devices remain important. No credential fields were added. The existing connector service assigns token input directly to a placeholder encrypted_token field. Do not use it as a production vault.

No new access to actual enterprise data. Source visibility can change after delivery. A grant recheck cannot retract previously copied text. The known wildcard coverage defect, provider ACL synchronization, certified snapshots, atomic revocation, worker admission and composite release still block production. No activation of A1, guarded A3 or A4. No edits to tracked Oracle, AT01, historical corpora, manifests, guards or benchmark results.

## Verification record

Commands ran with Python 3.12.14, local dependencies, offline model flags, disposable storage and the separately prepared extraction package. In the command examples below ROOT is the productization worktree. The parent cache holds environment-specific tools and logs. See the application guide for clean environment equivalents.

| Check | Outcome and local evidence |
| --- | --- |
| From backend, python -m pytest -q -rs --tb=short -p no:cacheprovider --basetemp=../../.pytest_cache/prod-b3 tests | 234 passed, 5 skipped, 2 warnings. prod-b3.log. Skips cover isolated live models, BGE and Neo4j. Includes canonical, permission, revocation, V3 and workspace tests. |
| From frontend, npm.cmd test -- --maxWorkers=2 | 64 passed, 2 skipped. prod-ui5.log. Optional live backend suite skipped. |
| From frontend, npm.cmd run build | Passed. prod-build4.log. Vite reports 504.13 kB main JS, 158.10 kB gzip. Review route splitting before release. |
| From the LF baseline export in ../.pytest_cache/prod-lf/tide-research, python verify_team.py --all | 891 passed, 7 skipped for optional live graph and model probes. prod-team3.log. Includes all five strict AT01 lanes on 94 checkpoints, 470 fresh comparisons. No guarded credit. |
| Independent Oracle stage of the same command | 3,241 passed. No productization code injected into the Oracle. |
| From ROOT, python tide-research/benchmarks/conversation/product_browser.py --executable $env:CHROME_PATH --output ../.pytest_cache/product-acceptance | Passed using real React, FastAPI, disposable SQLite, real Chroma and synthetic identities, grants and graph driver rows. No live provider or model acceptance. |

Counts do not add retries or overlapping tests. The research and Oracle run used git -c core.autocrlf=false archive of the parent for tide-research, tide-oracle, docs and backend, with a new TEMP and TMP directory. The only new research-tree files in this worktree are UI harness code and documentation. Backend tests and browser journeys ran against the productization implementation. Existing frozen files were never regenerated.

Earlier attempts encountered a Windows pytest temporary-directory denial, an incomplete export missing the specification and frozen backend inputs, and missing document_corpus and Playwright imports. The final environment included the upstream tests directory. One loaded backend run also returned budget_exhausted in the revocation test. The full retry passed unchanged thresholds. This sensitivity deserves independent timing review. Initial UI tests exposed duplicate labels, storage-key and excerpt expectations and a narrow mock. The first font import used an unavailable subset path. Switched to package index styles, corrected the controls and updated ordinary UI tests for tenant scope and neutral waiting copy. A stale harness variable was removed. No research expectations changed.

## Browser evidence

The controlled Developer asked about an author and committer, copied a response, checked the citation destination, selected an earlier answer, selected a typo match by keyboard, inspected CSV and PDF evidence, restored history, filtered the graph, copied a commit identifier and was denied administration. The run checked removal of private excerpts after reload, rejected image input, renamed and deleted a conversation and switched to an Administrator. The Administrator inspected connectors, users and operations and validated a Markdown file. The browser checked the citation href without visiting an external provider. Automated tests separately cover auth failures and stale sources. No real admin mutation, live graph, external provider login, audit service, persistent library action or real model failure was tested by this browser run.

Local PNG inventory in the parent .pytest_cache directory follows. These screenshots are excluded from Git. Pre-existing screens were captured where practical. New features have only after images. No fake job pages were created.

- product-before/ contains empty-390, empty-820, empty-1440, answer, follow, connectors and login. The last is the already signed-in login route.
- product-acceptance/ contains empty-390, empty-820, empty-1280, empty-1440, login, copy, follow, mention, files, processing, excerpts, table, mobile-answer, unsupported, graph, inspector, denied, connectors, operations, users and library. Desktop empty includes Try Asking. The follow screenshot includes selected context.

## Publication proposal

Review only the following productization paths, rerun the browser and security gates independently, then request new authorization before staging, committing or publishing this branch. Exclude screenshots, temporary services, credentials, parent provider work and guide assets. Use a separate pull request and inspect its own hosted CI before integration. No changes to main or phase-2-integration.

## Exact local inventory

- `backend/api/profile.py`
- `backend/api/workspace.py`
- `backend/main.py`
- `backend/schemas/chat.py`
- `backend/schemas/user.py`
- `backend/services/attachment_worker.py`
- `backend/services/controlled_conversation.py`
- `backend/tests/test_workspace.py`
- `docs/application-workspace.md`
- `frontend/index.html`
- `frontend/package-lock.json`
- `frontend/package.json`
- `frontend/src/App.tsx`
- `frontend/src/components/chat/ChatInput.tsx`
- `frontend/src/components/chat/ConnectedSources.tsx`
- `frontend/src/components/chat/ContextSources.tsx`
- `frontend/src/components/chat/SuggestedQuestions.tsx`
- `frontend/src/components/chat/WaitingStatus.tsx`
- `frontend/src/components/chat/sourceLabel.ts`
- `frontend/src/components/graph/EntityDetails.tsx`
- `frontend/src/components/graph/KnowledgeGraphCanvas.tsx`
- `frontend/src/components/graph/graphLabels.ts`
- `frontend/src/components/layout/AppShell.tsx`
- `frontend/src/components/layout/AppSidebar.tsx`
- `frontend/src/components/layout/RightPanel.tsx`
- `frontend/src/hooks/useAuth.tsx`
- `frontend/src/hooks/useChat.tsx`
- `frontend/src/main.tsx`
- `frontend/src/pages/AccountPage.tsx`
- `frontend/src/pages/ChatPage.tsx`
- `frontend/src/pages/ConnectorsPage.tsx`
- `frontend/src/pages/HomePage.tsx`
- `frontend/src/pages/KnowledgeGraphPage.tsx`
- `frontend/src/pages/LoginPage.tsx`
- `frontend/src/pages/Operations.tsx`
- `frontend/src/semanticSearch.test.tsx`
- `frontend/src/services/api.ts`
- `frontend/src/styles.css`
- `tide-research/benchmarks/conversation/product_browser.py`
- `tide-research/benchmarks/conversation/product_journeys.py`
- `tide-research/docs/research/v3-application-integration-handover.md`
- `tide-research/docs/research/v3-productization-qualification.md`
