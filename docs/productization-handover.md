# Productization integration handover · 26 December 2026

**GO for controlled local review. NO-GO for production or a shared-branch merge.** The user explicitly completed and accepted personal browser review of the final product, including thumbnails, larger uploads and the conversation layout. The accepted UI was frozen. The release preparation separated local account configuration, added dependency notices, updated the browser checks and reconciled historical instructions.

The branch is [feature/abhishikth-phase2-productization](https://github.com/AwesomeWiz/ekos/tree/feature/abhishikth-phase2-productization). Its parent is `0244412799e7ae0f036c8c2f4057f90ce82ec5f8`. The executable change is `1ca731be16e78987a4f101513fac6a30e935060e`. The publication commit adds only documentation and [the inventory](productization-manifest.sha256). Pin the commit containing this handover and verify its parent before integrating. The manifest covers all changed files except itself, using SHA-256 of Git blob contents. Use an LF checkout or git cat-file for verification.

## Running the accepted application

Follow [local setup](local-v3-review.md). In separate CMD windows from the worktree root, run `start-backend.cmd --review-v3` and `start-frontend.cmd --review-v3`. Use http://127.0.0.1:5174/login with the approved account. The API binds to 127.0.0.1 on port 8002. The ignored account snapshot is read-only in this mode. Only use trusted local runtime packages. The nested checkout also looks for existing Python and extractor dependencies under its parent. For independent use supply EKOS_ROOT and EKOS_PY pointing to a trusted environment. The private JSON binding must be provisioned separately. No recipient travels with the branch.

Review uses a four-hour, process-local synthetic snapshot with active principal, tenant, permission and expiry checks. The operator controls the local files and must protect them. This is not an enterprise authorization issuer. No source grant is created or renewed. Standard application admission is independent. See [workspace](application-workspace.md) and [current backend interfaces](../tide-research/docs/research/v3-application-integration-handover.md). Earlier qualification and refinement notes describe earlier checkpoints.

## Acceptance evidence

| Check and command | Result |
| --- | --- |
| Backend, Python 3.12 from backend, `python -m pytest -p no:cacheprovider -q tests -rs --tb=short --basetemp <unique-local-directory>` | 238 passed, 5 skipped for external models, embeddings or graph environments. Two dependency deprecation warnings. Includes upload, interrupted stream cleanup, fuzzy matching, ambiguity, natural answers, follow-ups, graph-to-chat, source withdrawal, outsider and expiry checks. |
| Frontend, `npm.cmd test -- --maxWorkers=1` | 68 passed, 2 skipped. One follow-up test hit 5 seconds during a concurrent two-worker run. Full serial rerun passed at the original threshold. |
| Frontend, `npm.cmd run build` | Passed. Initial JS 348.09 kB, gzip 110.46 kB. PDF.js 451.89 kB plus a separate worker, loaded on demand. |
| `python tide-research/benchmarks/conversation/product_browser.py --executable <Edge> --output <new-private-directory>` | Completed on loopback with disposable identities, controlled conversation, fixture embeddings and mocked graph reads. 21 local captures. Includes invalid image removal, actual PDF canvas, table locator, CSV, clipboard, denial and library preflight. A Windows connection reset was logged during the run. No live provider qualification. |
| `python tide-research/verify_team.py` on a clean LF export of staged backend, docs, tide-research and tide-oracle | 363 passed, 4 optional Neo4j skips. Independent Oracle 3,241 passed. Strict fresh replay uses 94 checkpoints across five lanes, without guarded credit. |
| Private launcher binding check | Read-only configuration and snapshot installation succeeded without opening another server. Missing configuration fails at startup. The regression rejects missing or mismatched tenant and denies a different authenticated user. |

Backend verification used isolated SQLite, offline model settings, the worktree backend and tide-research imports, and locally installed extractor, upstream test helpers and vendor dependencies. The initial Windows run passed the research stage but failed the independent byte check for at01-replay-v1.json. All four working fixture files had CRLF conversion. Canonical Git bytes matched every frozen Oracle digest and the working files differed only by line endings. No fixtures were rewritten. Keep the independent Oracle, historical benchmarks, four provisional C-09 guards, P-14, P-17 and A1-M0 r2 decisions protected. Earlier research experiments and [large-file measurements](attachment-review.md) were not rerun or added to these counts.

The existing GitHub workflow runs the strict research and Oracle stages only. A separate frontend job can use Node 24, npm ci, serial tests and the production build with read-only permissions. A complete backend job first needs a reproducible pinned extractor and its tests, bounded Chroma and model dependencies, and disposable storage. Do not inject developer environments or credentials. No workflow or protected check was changed. Hosted results must be checked against the publication SHA.

## Scope and release decisions

| Capability | Decision and required evidence |
| --- | --- |
| Product UI, profile, fixture graph, bounded review chat, suggestions and citations | GO for controlled review only. Verify status and denial again against the combined application. |
| Private file previews and request-local excerpts | GO with approved controlled files. Authenticated GET /api/workspace/attachment-limits governs multipart submission. PDF and CSV 25 MiB each, PNG/JPEG/WebP 20 MiB, TXT/Markdown 10 MiB, ten files and 100 MiB total. PDF and image availability depend on installed support. Temporary server input is cleaned up. Client previews remain in memory. Five bounded lexical excerpts, no full-document model submission. |
| Administrative operations and document preflight | GO only under applicable development permissions. Local V3 blocks mutations and library validation. NO-GO for durable library publication, full document ACLs and production administration. |
| Enterprise sources and cross-source temporal answers | NO-GO until coverage, snapshot certification, contributor closure and recipient-bound release pass together. |
| File calculations, OCR, Office, AI image or general diagram interpretation | NO-GO. Rendering and inspection do not establish those capabilities. |
| Distributed text and vision, production A1, guarded A3, A4 and deployment | NO-GO pending separate admission, contract closure and measured independent evaluation. |

## Integration sequence and owners

These are dependencies and review requests. No owner sign-off is implied. The linked API handover specifies request fields, denial conditions and test cases.

1. **Arnold** should provide reproducible GitHub, Jira, Slack and Confluence ingestion with source instance, canonical resource key, immutable publication, revisions, digests, per-type coverage and valid/transaction time. Package physical extraction and geometry with stable page, table and cell locators. Supply durable document revision and replacement operations, idempotent sync and permanent library ingestion. Confirm production A1 prerequisite ownership before assigning implementation.
2. **Antony** should bind certified snapshots to the authenticated recipient, organization, complete contributor chain, data and authorization lineages and current grants. Require composite release with withdrawal, revocation, replay, expiry and dispatch checks. Supply persistent document permissions, publish/withdraw APIs, credential protection, secured administration, audit integrity and remote model admission.
3. **Alen** should independently verify application behavior, authorization denials, resource pressure, research results and Oracle isolation. Review A1 decisions and acceptance criteria. Confirm RTX 4050 availability and qualify a vision worker only with approval and verified transport.
4. **Abhishikth** should pin and integrate approved teammate commits, reconcile the application execution paths and test canonical identities end to end. Qualify distributed text and vision separately, calibrate research costs, measure latency, memory, evidence quality and failure recovery, then prepare deployment and rollback.

Before system-wide acceptance, replay genuine authorized ingestion through search, graph, chat, document revision and withdrawal. Check mixed tenants and contributors, stale publications, ambiguous references, collisions, revocation before dispatch, service outages and concurrent resource limits. Require repeatable migrations and restoration, protected secrets, reviewed audit records, verified worker identity and transport, independent research comparisons and explicit release approval. Keep fresh and guarded results separate.

## Redistribution and exclusions

The [frontend notices](../frontend/public/THIRD_PARTY_NOTICES.txt) include OFL 1.1 for DM Sans and Source Serif 4, Apache 2.0 for PDF.js and the installed JavaScript runtime license texts including Papa Parse. Preserve them in distributions. Backend dependencies are installed separately. No private account snapshot, binding, credentials, authorization receipts, provider data, attachments, evidence captures, model files, databases, logs or recovery archives are part of this change.
