# Phase 1 search authorization handoff · Antony Jose

`GET /knowledge/search` lacks application authentication and tenant-scoped retrieval at baseline `8bf84f9d887808e2a3824e33fcc71ffb70ecd69b`. Treat the route as a blocker for production integration wherever the Phase 1 application or route can reach enterprise data. The isolated exact evaluator uses synthetic inputs and has no dependency on this path.

## Evidence and conditions

| Request-path component | Finding |
| --- | --- |
| Application and middleware | FastAPI registers CORS as the only user middleware. CORS governs browser origins. The application’s lifespan handles database setup. Neither establishes a principal for this route. The knowledge router is included directly, outside the default `/api` prefix. [Application](../../backend/main.py#L89) |
| Router and handler | The router and `search_knowledge` handler declare no auth or tenant dependency and pass only the query and requested result count to retrieval. [Route](../../backend/api/knowledge.py#L5) |
| Chroma | The legacy `semantic_search` call passes a query embedding and result count without an organization/connector scope. The response assembly contains document text and metadata. [Semantic retrieval](../../backend/knowledge/retrieval.py#L17) |
| Neo4j | The legacy graph search matches by text and loads neighboring graph records. It has no tenant or authorized resource filter for the starting node, relationships, or neighbors. [Graph retrieval](../../backend/knowledge/retrieval.py#L40) |
| Comparison path | `/api/search` declares a current-user permission dependency and applies tenant/connector filtering to Chroma. This confirms that the legacy route is a separate path. A graph ACL review is still necessary for any replacement handling graph results. [Scoped search](../../backend/api/search.py#L21) |

The check ran against the locally imported FastAPI application using in-memory SQLite configuration. Generated OpenAPI declared security on `POST /api/search` and no security on `GET /knowledge/search`. `app.user_middleware` contained only `CORSMiddleware`. Reading the handler and retrieval service confirmed that neither performs its own authorization. This verification inspected route metadata and source without executing a retrieval request or contacting a datastore. Production reachability and any independent network or gateway controls remain unverified.

If an application instance makes the route reachable and its Chroma or Neo4j connections contain enterprise data, an unauthenticated caller could receive indexed text and metadata or graph entities and relationships. On a shared data plane, an authenticated caller could also receive records from other tenants, because the path establishes no retrieval scope. Actual contents depend on the instance’s configured stores and indexed data.

## Remediation and acceptance

1. Remove or disable the legacy route in the production build if it has no remaining consumers. If compatibility requires the route, apply the authenticated `connectors:read` boundary before constructing retrieval, then require a verified tenant and authorized connector and resource scope on both stores. For graph retrieval, authorize the start node, edges, intermediate nodes and returned endpoints. Missing identity, scope or policy must fail closed before data retrieval.
2. Use a separate product remediation change reviewed by Antony. Preserve the research baseline commit. Limit baseline execution to a local or isolated research environment with public or synthetic inputs.
3. Run isolated regression tests with mocked stores or two synthetic tenants. Verify unauthenticated and unauthorized requests are rejected before any retrieval call, no-scope requests cannot fall back to global retrieval, authorized requests return only allowed records and graph paths, and a revoke or policy outage blocks stale evidence. Cover graph fallback, identical identifiers in opposing tenants and the final serialized response. If the route is removed, assert it is absent and authorized `/api/search` and `/api/chat` still pass their existing tests.
