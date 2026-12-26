# Productization refinement review · December 25, 2026

Historical record, superseded by attachment-review.md and the final personal browser acceptance. **GO for continued controlled review. NO-GO for publication or production.** The application is running locally. Browser sign-in for the new acceptance cycle remains outstanding. The earlier browser session cannot attest to this revision.

## Recovery and launch

Branch `feature/abhishikth-phase2-productization`, HEAD `0244412799e7ae0f036c8c2f4057f90ce82ec5f8`. The pre-refinement archive is private and excluded from publication.

Use two CMD windows when the ports are free.

```cmd
start-backend.cmd --review-v3
start-frontend.cmd --review-v3
```

Open http://127.0.0.1:5174/login and sign in directly. Port 8002 hosts the development API. The backend was restarted with the existing launcher and the existing Vite server served the updated components. The frontend launcher was inspected without restarting the running server. Review startup creates a four-hour, single-principal controlled snapshot, using the existing read-only account copy and a process-local signing key. Restart invalidates prior sessions. No genuine grants were issued or renewed.

The [attachment follow-up](attachment-review.md) supersedes the WP3 limits, visual preview and attachment acceptance entries below.

## Engineering and evidence

| Package | Outcome and limits |
|---|---|
| WP0 | Checkpoint verified. Git comparison found no tracked research or Oracle changes. The four preexisting untracked research files were compared to the archive. |
| WP1 | The flex child .conversation used to own both overflow and the 840 px cap. It now spans the workspace. Its inner .reading-column owns the cap and padding. The header and footer are siblings. ResizeObserver follows the bottom when within 40 px. An explicit new turn requests the bottom. |
| WP2 | A single textarea grows from 28 px to the lesser of 168 px or 24dvh. Internal scrolling starts at the cap. Enter submits, Shift+Enter wraps, composition events and key code 229 are excluded. Stop waiting cancels client waiting. |
| WP3 | Up to three 512 KiB documents. TXT, Markdown and CSV show escaped plain text up to 16 KiB in a modal dialog. Escape and close use native dialog handling. PDF cards explain preview limits. No image uploads, thumbnails, visual inference or PDF renderer. Submitted file names and sizes stay with the turn in memory. Reload clears file turns to a notice. |
| WP4 | Shared CSS uses base-select and picker styling with platform keyboard, top-layer positioning and native fallback. Edge showed themed depth and relationship menus. Entity checkboxes support Escape and outside click. Other browsers remain untested. |
| WP5 | Uniform 19 px outline icons including distinct user management. Removed chat search and retained history, rename and delete. Preserved EKOS logo, Source Serif 4 and DM Sans. |
| WP6 | The opaque right rail reserves 60 px for the toggle, with overflow below it. Confirmed by scrolling the home panel. |
| WP7 | Semantic synchronization table, grouped permissions, local dates with zone and original value in title, distinct status labels. Role mutations and connector changes are unavailable in review. Admin and library rendering have component-test evidence only. |
| WP8 | The previous action sent a display string and the compiler had no project description mapping. Review now sends the graph ID as a hint and rechecks ID and wording on the acquired graph. V3 reads overview or component documentation. All five node prompts produced sources in route tests and mismatched IDs returned none. The ID is local to the fixture. No production identity contract is implied. Direction arrows and readable labels added. Search covers the loaded sample, while hops count undirected traversal over filtered edges when search is empty. |
| WP9 | Source markers focus answer-specific context. The sidebar shows locators, excerpts and exact recorded dates when available. Direct source links still use the existing URL checks. Copy strips generated section heading markup. The selected answer is covered by component tests. |
| WP10 | Review-only wording normalization follows authorization. Exact matches and aliases win. Bounded edits and prefixes use the eligible component set. Multiple candidates prompt clarification. Typed V3 compilation, strategy selection, contributor verification and final freshness checks remain in place. Dates and authors are formatted after verification. |
| WP11 | The read-only workspace describes actual fixture coverage. Active registration alone gives no verification. Permanent document publication and provider access remain blocked. |
| WP12 | Checked signed-out layouts, menu navigation, escape, unsupported file handling and access denial across different test layers. Full keyboard, assistive technology, contrast and authenticated device coverage remain open. |
| WP13 | Initial JS dropped from 504.13 kB (158.10 gzip, prior prod-build4.log) to 341.08 kB (108.00 gzip). Markdown loads separately at 168.54 kB (51.26 gzip). CSS 53.25 kB (11.82 gzip). Build passed without the earlier large-chunk warning. Total JS for sessions loading both chunks is 509.62 kB. |
| WP14 | Partial. Real signed-out Edge and React, authenticated disposable FastAPI route tests and controlled service checks were run separately. No signed-in browser success is claimed. |

## Browser measurements and screenshot paths

Captures are retained outside Git. Reviewed the contact sheet `sheet.png` and individual captures. The signed-out path used ten actual submissions. Each answer correctly required sign-in. This demonstrates layout only.

| Screenshot | Observed result |
|---|---|
| signin.png, guest.png | Sign-in, welcome, compact prompt, navigation and review banner |
| guest-long.png, left-only.png, guest-right.png, guest-both.png | At 1440 × 858 the scroll owner measured 890, 1072, 1142 and 1324 px wide respectively. The right edge had a 0 px gap to the rail in each case. Scroll position 300 survived left collapse. |
| guest-expanded.png | Input grew from 28 to 148 px. The viewport shrank from 659 to 539 px. No composer overlap observed. |
| guest-1280.png, guest-820.png, guest-390.png | Laptop, tablet, mobile. Document dimensions matched viewport. Scrollbar still at rail boundary. |
| sticky.png | Panel scrollTop 185 px. Toggle bottom 46 px and scroll area top 60 px. |
| guest-graph.png, depth.png, relationship-menu.png, entity-filter.png | Access gate and controls. Depth moved to 3 with keyboard input. Escape closed the entity menu. No protected graph content shown. |

The 6 px Edge thumb used translucent green-grey, rounded ends, a transparent track and hidden buttons. Standard thin styling is the fallback. No white strip or native arrows were visible. The first pass exposed filled navigation glyphs and a crowded mobile graph header. Both were adjusted and recaptured.

**Pending browser evidence** includes actual signed-in answer text and latency, long assistant output, attachment selection, preview, removal, upload and submitted cards, error recovery, clipboard contents, citations and technical details, graph data, filters, inspector and graph-to-chat, connected sources, permitted administration, synchronization and library. No admin privileges were added. The visible browser still needs local user sign-in. No private credentials were read.

## Intelligence checks

The old review answered “Who authored Relly?” through an alias and returned a generic absence message for both repository overview and architecture. New controlled records in backend/services/local_review.py describe the project, client, routing and proposed changes. These are illustrative fixture facts only.

| Service input | Observed response or evidence | Elapsed ms |
|---|---|---|
| Who authored Relay? | Dana authored Relay. [S1] · a | 125 |
| Who authored Realy? / Reelay? / Rely? / Reley? | Each resolved to Dana and a | 47 / 47 / 31 / 63 |
| Who built Re lay? | Dana and a | 46 |
| Who authored Relay and when? | Dana, 01 January 2026 at 09:00:00 UTC · a | 63 |
| Who committed Console and when? | Ira, 02 January 2026 at 10:00:00 UTC · b | 62 |
| Who committed that? after Realy | Kay committed Relay · a | 47 |
| Who authored Audi? | Clarification between competing candidates, no sources | 16 |
| Who authored @Relay? | Exact identifier unverified, no sources | below timer resolution |
| Describe the architecture / Tell me about Controlled review / Relay. | Console submits jobs to Relay, which routes them to a worker. Cited overview | 31 / 32 |
| Who authored Unknown? | Insufficient accessible evidence, no sources | 15 |

The 22 original guide checks were inspected for text and locators at service level. The five new typo/spacing probes above matched their intended entity and field. No false binding was observed in the listed negative controls. A separate test rejected another principal, an expired observation and mismatched graph IDs. This is a small selected sample. A unique near match can still be unintended. Arbitrary rewording, longer conversations, general acronym or semantic resolution and broad robustness remain unqualified. The review uses typed execution and controlled documentation excerpts. Archived Chroma and BGE do not participate. No new model or remote inference was used.

## Regression record

From frontend, ran `npm.cmd test` and `npm.cmd run build`. Final result 68 passed and two credential-dependent live tests skipped. Initially two tests expected obsolete raw status labels. Added paused handling and aligned the assertions to the friendly labels, then added coverage for previous-turn context, safe file preview, administration and library admission.

From backend with the launcher's Python 3.12 packages, offline mode, in-memory POSTGRES_URL, and the existing t2/upstream/tests directory on PYTHONPATH, ran the following with a unique temporary base.

```cmd
python -m pytest -p no:cacheprovider -q tests/test_review_refinement.py tests/test_workspace.py tests/test_native_knowledge.py tests/test_controlled_conversation.py --tb=short
```

Final result 12 passed with two deprecation warnings. The first run had two missing document_corpus imports. Adding the existing fixture directory resolved both. Browser command used the local Playwright installation with Edge via `python ..\.pytest_cache\guest_refine.py` from productization. Earlier passes and overlapping checks are excluded from totals. Git diff whitespace validation passed with Windows line-ending advisories. No full frozen research rerun, regeneration or changed Oracle, AT01, V2/V3 corpus, benchmark, Task 2/3, C-09 or C-17 code.

## External admission

Verified origin heads for Arnold's document extraction at `b53dda861addd69ba95ba8a9bae6f2188396bb72` and Antony's Phase 2 at `c9b6117af5ead71fd25396830b5bacd7dc4cea60`. Tree inspection found extraction storage and no qualified end-to-end document publication, contributor grant, withdrawal and composite recipient release integration for this application. Arnold's canonical publication/revision coverage and Antony's resource-specific approval and composite release are still required. No claim of a complete upstream audit. The review account copy has zero GitHub publications and grants. The historical 83 vectors lack required identity bindings. Library validation stays preflight-only in its supported mode. Calculations over uploads, persistence, vision, distributed inference, multi-source temporal reasoning, production A1, guarded A3 and A4 remain gated.

## Files changed in this cycle

- `backend/api/chat.py`
- `backend/schemas/chat.py`
- `backend/services/knowledge_chat.py`
- `backend/services/local_review.py`
- `backend/services/review_language.py`
- `backend/tests/test_review_refinement.py`
- `docs/local-v3-review.md`
- `docs/refinement-review.md`
- `frontend/src/App.test.tsx`
- `frontend/src/components/chat/AnswerMarkdown.tsx`
- `frontend/src/components/chat/ChatInput.tsx`
- `frontend/src/components/chat/ConnectedSources.tsx`
- `frontend/src/components/chat/ContextSources.tsx`
- `frontend/src/components/chat/FileCard.tsx`
- `frontend/src/components/chat/SuggestedQuestions.tsx`
- `frontend/src/components/graph/EntityDetails.tsx`
- `frontend/src/components/graph/GraphToolbar.tsx`
- `frontend/src/components/graph/KnowledgeGraphCanvas.tsx`
- `frontend/src/components/layout/AppSidebar.tsx`
- `frontend/src/connectors.test.tsx`
- `frontend/src/hooks/useChat.tsx`
- `frontend/src/pages/ChatPage.tsx`
- `frontend/src/pages/ConnectorsPage.tsx`
- `frontend/src/pages/HomePage.tsx`
- `frontend/src/pages/KnowledgeGraphPage.tsx`
- `frontend/src/pages/Operations.tsx`
- `frontend/src/pages/UsersPage.tsx`
- `frontend/src/semanticSearch.test.tsx`
- `frontend/src/services/api.ts`
- `frontend/src/styles.css`
- `frontend/src/users.test.tsx`
