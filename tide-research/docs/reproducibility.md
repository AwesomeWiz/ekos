# Research reproducibility · M1

## B1 · Phase 1 GraphRAG

Verified baseline object `8bf84f9d887808e2a3824e33fcc71ffb70ecd69b`. `git cat-file -t 8bf84f9` returned `commit`. `git diff 8bf84f9 -- backend docker` was empty. The backend regression suite therefore exercised the baseline source in place. The product path for B1 is `POST /api/chat`. It uses scoped Chroma retrieval with three vector results, normalized BGE embeddings and cosine distance, optional Neo4j graph context, and the local Ollama generation endpoint. Configuration defaults are `BAAI/bge-base-en-v1.5`, `qwen3:1.7b`, `http://localhost:11434`, and `bolt://localhost:7687`. Graph queries are bounded and may fall back to Chroma-only when Neo4j is unavailable. Record which graph mode actually ran. [Chat path](../../backend/api/chat.py) · [Settings](../../backend/config/settings.py) · [Neo4j setup](../../docker/docker-compose.yml)

| Local verification environment | Observed values |
| --- | --- |
| Runtime | Windows AMD64, CPython 3.12.14, pytest 9.1.1 |
| API and SQL | FastAPI 0.141.1, Starlette 1.7.0, Uvicorn 0.53.0, SQLAlchemy 2.1.0, Pydantic 2.13.5, pydantic-settings 2.15.0, httpx 0.28.1 |
| Retrieval/model clients | ChromaDB 1.5.9, sentence-transformers 5.7.0, Torch 2.14.0, transformers 5.17.0, NumPy 2.5.3, Neo4j Python driver 6.3.1 |
| Scope of run | 166 backend regressions, isolated SQLite and temporary Chroma, local test doubles for model inference and external services, one Starlette/httpx deprecation warning |

For a fresh environment, create an isolated checkout and install the baseline dependencies. The requirements contain ranges. Capture a full resolved dependency manifest, platform and versions for each experiment.

```powershell
git worktree add --detach ../aekos-phase1-baseline 8bf84f9d887808e2a3824e33fcc71ffb70ecd69b
Set-Location ../aekos-phase1-baseline
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
New-Item -ItemType Directory -Force .pytest_cache | Out-Null
$db = Join-Path (Resolve-Path .pytest_cache) 'phase1-regression.db'
$env:POSTGRES_URL = 'sqlite:///' + $db.Replace('\', '/')
.\.venv\Scripts\python.exe -m pytest -q backend/tests
```

For a separate local product run, set an isolated SQL/Chroma path and Neo4j database with fresh fixture identities, configure the models above or record intentional overrides, and seed the app from the baseline `backend` directory. Run the registered authenticated chat path on loopback. The repository has a GitHub demo ingestion path and `backend/scripts/github_to_neo4j.py` as a separate graph fixture entry point. For comparative experiments, use a frozen public or synthetic corpus that supplies equivalent Chroma chunks, Neo4j data and connector/tenant scope. Record both stores’ identifiers and ingestion manifests. Live connector sync produces a changing corpus and is suitable for smoke testing only. [Baseline requirements](../../backend/requirements.txt) · [Demo seeding](../../backend/scripts/seed_demo.py) · [Graph fixture ingestion](../../backend/scripts/github_to_neo4j.py)

```powershell
Set-Location backend
..\.venv\Scripts\python.exe scripts/seed_demo.py
..\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

Use an authorized test identity, the fixed query trace, and a clean baseline graph/vector corpus. Record full dependency versions, backend SHA, OS and hardware, Neo4j image digest, Ollama version, model digest/tag and decoding settings, BGE checkpoint revision and normalization, data and query trace hashes, tenant policy, connector sync scope, and availability/fallback mode. Exact local model artifact digests and an end-to-end corpus run are pending. The mock-based regression result verifies compatibility. It is not an answer-quality or latency measurement. The [security handoff](phase1-security-handoff.md) gives the conditions for isolated use.

## B0 · Fresh exact query reference

M1.4 executes all four v1 templates over fixed in-memory facts. The fixtures use schema v1, UTC instants, explicit committed and policy epochs, immutable source references and hand-labeled witnesses. Membership runs use scope-specific synthetic mapping revisions and content digests. The ownership metamorphic test uses seed `91417`. The issue permutation tests use seed `17203`. The runtime core passed a standard-library-only smoke test on all four entry points. The regression run used pytest 9.1.1 and CPython 3.12.14.

```powershell
python -m pytest -q --strict-config --strict-markers tide-research/tests
Get-ChildItem tide-research/tests/fixtures -Filter '*.json' | Get-FileHash -Algorithm SHA256
```

The verified SHA-256 values are `60637045c7c34f78ce5c33eed07513fbbfca985d16ef259aed6740fd9df09a51` for ownership, `a3c3bf6afac3499dd0f16c412e14a64b85b6131715908fe56a9d344d04a570f8` for List/Count, and `cef1360da68e7168c8a50bd031dc1fca69da655260750f0aff12a1a8856bd812` for Resolvers.

Record the tested TIDE revision and fixture hash when releasing or comparing artifacts. This continuation is workspace work atop the B1 commit and has no distinct TIDE release SHA yet. Keep adapter statuses and evidence comparisons available to the independent oracle. The test full witness lists measure correctness on this corpus and contain no performance comparisons. [Synthetic corpus](../tests/fixtures/ownership-v1.json) · [Executable comparison](../tests/test_adapter_contracts.py)

## Future optimized TIDE

Reserve a separate experiment manifest for optimized execution. Before collecting results, pin the optimized revision, use the same supported query semantics, snapshots, update trace, policy, corpus and hardware as B0 and compare canonical status, rows and witnesses against B0 and the independent oracle. Record initialization, query, maintenance and invalidation work, memory, and failures separately. Numerical comparisons await approved later milestones and executed experiments.
