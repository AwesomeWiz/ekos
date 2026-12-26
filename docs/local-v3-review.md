# Hands-on local V3 review

This launcher requires explicit operator setup. Use a consistent offline SQLite backup of an authorized compatible account store at `backend/.local-workspace/account.db`. Restrict the folder to the local operator. Create ignored `review.json` alongside it with string keys `principal` and `organization` for the approved existing active account with connectors/read. An optional `runtime_root` selects a trusted checkout for its environment files and storage paths. Never commit these files. There is no default recipient. Set EKOS_PY to your backend Python 3.12 executable if needed. Install dependencies and run npm ci in frontend before first use.

From the checkout root, start each command in a separate CMD window after stopping any application already occupying 8002 or 5174.

```cmd
start-backend.cmd --review-v3
start-frontend.cmd --review-v3
```

Open http://127.0.0.1:5174/login and sign in as the approved review user with your existing email and password. The backend issues a fresh signing key for each review process. If an old session is visible, sign out and sign in again. The trusted fixture snapshot is bound to the existing account and organization in the read-only account copy and stays active for four hours per review process. Restarting starts a new fixture-only session. Original source grants are independent.

The review uses the V3 fixture issuer, typed native turn, answer composer and evidence verification. Graph, lexical search and autocomplete read that same authorized fixture snapshot. Graph is a bounded fixture projection and its links reflect fixture membership and dependency metadata. Source cards show evidence locators under Technical details. They correspond to the fixture catalog, with no external provider URLs. The full fixture catalog comes from the Task 3 workflow corpus and the local review adapter.

## Questions and expected evidence

| Question | Expected answer | Locator |
| --- | --- | --- |
| Who authored Relay? | Dana | a |
| Who authored Relly? | Dana, via the explicit fixture alias | a |
| Who committed Relay? | Kay | a |
| When was Relay authored? | 2026-01-01 09:00 UTC | a |
| When was Relay committed? | 2026-01-01 10:00 UTC | a |
| What is the full SHA of Relay? | 40 ones, a synthetic SHA | a |
| Who wrote Console? | Mira | b |
| Who authored Consol? | Mira, via the explicit fixture alias | b |
| Who committed Console? | Ira | b |
| When was Console authored? | 2026-01-02 09:00 UTC | b |
| When was Console committed? | 2026-01-02 10:00 UTC | b |
| What is the full SHA of Console? | 40 twos, a synthetic SHA | b |
| Who implemented Update? | Noor | e |
| Who committed Update? | Kay | e |
| When was Update authored? | 2026-01-03 09:00 UTC | e |
| When was Update committed? | 2026-01-03 10:00 UTC | e |
| What is the state of pull request 17? | Open | p17 |
| Who opened pull request 17? | Ira | p17 |
| What is the state of pull request 21? | Closed | p21 |
| Who created pull request 21? | Noor | p21 |
| What does Console depend on? | Relay | b, a |
| Who committed that? | Kay, immediately after asking who authored Relay | a |

Type @Relly for the authorized Relay suggestion. A selected suggestion inserts wording. The chat compiler resolves that wording independently. Relly and Consol remain explicit aliases. The review also resolves a unique one-edit match for alphabetic component names of at least four characters, or a unique prefix of at least four characters. Try “Who authored Realy?”, “Who built Re lay?”, “Who committed Console and when?” and “Describe the architecture”. The project explanation comes from controlled documentation. Try “Who authored Audi?” to see clarification for Audit versus Audio. Technical identifiers are excluded from fuzzy correction. See [the refinement review](refinement-review.md) for measured limits.

## File inspection

Use the paperclip with approved local files. The defaults allow ten files and 100 MiB combined. PDF and CSV allow 25 MiB each, PNG/JPEG/WebP 20 MiB and TXT/Markdown 10 MiB. See [attachment review](attachment-review.md). For CSV, create a file with header `Project,Units` and row `Relay,42`. Attach it and ask `Relay`. Expect the excerpt `Relay | 42` with row 2 in the source card. For PDF, choose an approved one-page PDF containing a distinctive term and ask for that term. Expect a page locator. PDF requires the pinned extractor and dependencies from the productization setup guide. File turns explicitly say Local file inspection and clear on reload. V3 calculations over uploads, image interpretation and document publication remain unavailable.

## Permission and release boundaries

The backing database remains read-only. Source configuration and account mutations are blocked in review mode. Local storage counts do not establish authorization. Genuine evidence requires canonical ingestion into disposable graph and vector stores and a new supported, approved source binding. Arnold owns source coverage and extraction, and Antony owns authenticated publication, grants and contributor-chain release. Uploads need a request-bound contributor and release contract before they can feed the V3 compiler. Admission, citations and denial should be independently evaluated with those contracts before enterprise use.

Run `start-backend.cmd --check` for dependency diagnostics. The standard launcher leaves controlled review off when the original flags are off. The review does not use Neo4j, Chroma, BGE or Ollama to answer its authored corpus.

## Historical verification record

No original store was imported or modified.

The V3 response service returned cited answers for all 22 questions above using the existing review identity. A different principal was denied acquisition. The fixture graph returned five nodes and five directed edges, and lexical search for dispatch returned two hits in a service-level check. The file worker returned the expected CSV row and PDF page references. The running API recorded sign-in, profile, connector-list, chat and graph HTTP 200 after sign-in. HTTP status alone does not verify the browser rendering or factual answer. Search, suggestion and attachment service checks are distinct from browser acceptance.

Targeted backend tests reported 11 passed. Frontend tests reported 64 passed and 2 skipped. The production build passed with the existing bundle size warning.
