# AEKOS application workspace

## Using the workspace

Sign in through /login. Select New chat or a Try Asking example to begin. Examples submit immediately. Type @ followed by at least two characters to look up eligible GitHub metadata in the controlled conversation lane. Arrows move between results, Enter inserts a title and Escape closes suggestions. The reference is a wording aid. The answer resolver still checks identity and ambiguity on the submitted question. Include the repository when names overlap. A result does not confer access.

Enter sends and Shift+Enter adds a line. Stop waiting abandons the browser request. The server may continue. Retry and Ask again create another turn using the current authorization. Copy operates on that turn. Open a citation to follow its source, or choose Inspect sources to focus the corresponding context panel. Cited controlled answers and other retrieved context have different labels. The latter is not proof of claim support.

Rename and Delete are in the conversation header. Delete affects this tab. At most 50 conversations persist per account and organization in session storage. Sign-out and expiration clear the tab's chat keys. A restored answer is a historical display. Revocation cannot erase content already released to the browser. Do not use a shared browser for sensitive content. Account shows permissions and a response-length preference for the current session on supported routes. It does not edit your organization identity.

In Knowledge graph, search by title or identifier, use filters and hops, drag nodes or background, zoom, fit and reset. The API returns at most six edges. The inspector shows direction and available metadata. The source connector's COMMITTED relationship can originate from author metadata. Check authored and committed fields separately before attributing work. Layout proximity has no evidentiary meaning.

## File inspection

Only use approved, nonsensitive controlled inputs. Choose files with the paperclip, paste or drop. The authenticated limits endpoint controls file selection. See [attachment settings and acceptance](attachment-review.md) for size, preview and processing restrictions.

Ask using terms present in the file. Results are up to five lexical excerpts from the first 500 characters of each unit. Inspect line, CSV row, PDF page and table cell references. An empty match does not disprove a fact. File requests do not query the shared knowledge base or a model. Reattach files for another inspection. Reload removes private file contents, questions and excerpts from chat history. Submitted files remain in browser memory for preview and retry until the conversation is discarded or the page reloads. No server file handles exist to reopen, share or withdraw.

## Administration

Administration shows application permissions, last recorded synchronization, a database probe, configured model names and PDF package detection. Check live services separately. User Management uses the actual organization-scoped user list, assignment and activation controls. Roles alone do not authorize reading a repository.

In Connectors, a manager can register a name and provider, rename a registration or confirm its removal. Removal calls DELETE and withdraws the binding. It does not erase provider data or guarantee physical deletion of indexed records. Configure secrets out of band under a separate approved configuration process. No new token input is provided. Test and Sync require their respective permissions. Sync can change a publication and invalidate grants. Never assume a successful sync creates access. Inspect returned counts and any indexing error. A disabled or missing action means permissions or configuration may be incomplete.

Knowledge library is an administrator-only preflight. Validation shows the file name, byte count, extraction units, digest and revision. Filter the most recent 50 inspections on the page. Navigate away to discard the results. No library revision is persisted. Document publication, ACL assignment, persistent history, withdrawal and deletion remain blocked.

## Local reproduction

Use an isolated clone or worktree of the reviewed application, Python 3.12, Node with npm and a local Chrome installation. Fetch the pinned Arnold objects first if absent. Use disposable directories. Never point the acceptance script at an enterprise service. PowerShell from the productization root follows.

```powershell
python -m venv .venv
$py = (Resolve-Path .venv/Scripts/python.exe).Path
& $py -m pip install -r backend/requirements.txt "jsonschema>=4.18,<5" playwright
& $py tide-research/benchmarks/task2/prepare.py
& $py -m pip install -r .pytest_cache/t2/upstream/requirements-extraction.txt
$env:PYTHONPATH="$pwd/backend;$pwd/tide-research;$pwd/.pytest_cache/t2/upstream;$pwd/.pytest_cache/t2/upstream/tests"
$env:ANONYMIZED_TELEMETRY='False'
$env:HF_HUB_OFFLINE='1'
$env:TRANSFORMERS_OFFLINE='1'
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run build
npm.cmd --prefix frontend test -- --maxWorkers=2
$env:POSTGRES_URL='sqlite:///:memory:'
& $py -m pytest -q -rs backend/tests
& $py tide-research/benchmarks/conversation/product_browser.py --executable $env:CHROME_PATH --output .pytest_cache/product-run
```

Set CHROME_PATH to a local executable. Choose a fresh output directory per run. The harness uses loopback and random ports, disposable users and storage, fixture embeddings and controlled graph rows. It shuts down its servers. The PDF fixture and document_corpus helper must both be on the Python path. No large model download is required.

## Configuration and operations

For a separate manual development session point POSTGRES_URL at a new SQLite file such as sqlite:///./local-workspace.db and CHROMA_PATH at a new private directory. Use a fresh JWT_SECRET from a secret manager, at least 32 bytes. Keep AEKOS_DEMO_MODE, AEKOS_CONTROLLED_CONVERSATION and AEKOS_KNOWLEDGE_V3 false by default. The isolated test harness alone sets the first two flags in development. Demo mode seeds development accounts. Never expose it publicly. V3 requires its own trusted provider. No provider or grants are created on normal startup.

Run from backend with python -m uvicorn main:app --host 127.0.0.1 --port 8012. In frontend set VITE_API_BASE_URL=http://127.0.0.1:8012 and VITE_API_PREFIX=/api and run npm run dev -- --port 5173. Use http://127.0.0.1:5173/login. Set CORS_ORIGINS to the exact approved origin list in JSON. API_PREFIX defaults to /api. GET / verifies HTTP liveness. GET /api/workspace/operations needs a real Administrator bearer session.

Production-like builds require AEKOS_ENVIRONMENT=production, an explicit protected JWT_SECRET, a separate POSTGRES_URL, restricted CORS_ORIGINS and disabled experimental flags. Use the built frontend/dist behind TLS. Configure CHROMA_PATH, NEO4J_URI, NEO4J_USERNAME, NEO4J_PASSWORD, OLLAMA_URL, LLM_MODEL and EMBEDDING_MODEL through the approved runtime. Keep local inference isolated. No worker admission is added. Startup calls SQLAlchemy create_all. There is no reviewed production migration command for this workspace and no new database columns. Back up relational data, grants, publication manifests, Chroma and graph state consistently. Verify restoration in isolation and fence stale grants before service. Block public rollout until identity, credential protection, migrations, backups, retention and resource isolation have been reviewed.

For 401 sign in again. For 403 check application permissions with the administrator. A missing result can mean missing coverage or inaccessible evidence. For 408 reduce input, for 413 or 422 check size, duplicates, format and encryption, and for 429 retry later. For 503 check admission flags and service readiness before retrying. Do not disable checks or grant broader access to clear an error.
