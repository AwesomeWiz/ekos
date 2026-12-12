# TIDE M1 · Standalone exact queries

The reference evaluator implements `service_owners`, `open_high_priority`, `count_open_high_priority`, and `issue_resolvers` v1 over certified in-memory bitemporal snapshots. The package uses the Python 3.11+ standard library. Tests use pytest, synthetic mappings, and hand-labeled evidence. [Evaluator contract and correctness arguments](docs/m1-exact-evaluator.md)

## Run the tests

Run from the AEKOS checkout root using a Python environment with pytest installed.

```powershell
python -m pytest -q --strict-config --strict-markers tide-research/tests
```

The separate Phase 1 regression suite uses the backend requirements and an isolated database.

```powershell
$testDb = Join-Path ([IO.Path]::GetTempPath()) "aekos-m1-$([guid]::NewGuid()).db"
$env:POSTGRES_URL = 'sqlite:///' + $testDb.Replace('\', '/')
python -m pytest -q backend/tests
```

## Repository audit and scope decisions

The audit started at clean `main`, commit `8bf84f9d887808e2a3824e33fcc71ffb70ecd69b`. The visible Git refs supplied the Phase 1 code and two Phase 2 drafts. No earlier standalone TIDE implementation, separate copy of the earlier TIDE instructions, or applicable `AGENTS.md` was found. The [TIDE research specification](../docs/phase%202/TIDE_Technical_Research_Specification_v1.0.docx) §§4, 6 and 7 define exactness. The [Phase 2 master specification](../docs/phase%202/AEKOS_Phase2_Master_Technical_Specification_v2.0.docx) §§4, 17 and 18 define subsystem boundaries. Both documents label themselves proposed. The current brief authorizes M1 and controls its sequencing. The standalone `tide-research/` directory within this checkout follows the master’s package boundary and makes the slice independently runnable while a separate repository or release is pending.

| Area | Verified current implementation and implications |
| --- | --- |
| GraphRAG and models | `backend/api/chat.py` calls the shared tenant-scoped Chroma retrieval path, adds bounded Neo4j context, and prompts Ollama directly via `httpx`. BGE supplies embeddings and Chroma serves cosine-ranked chunks. The Phase 1 design documents describe LangChain orchestration and the backend README describes an earlier demo. Use `/api/chat` at the audited commit as the GraphRAG control. |
| Storage and ingestion | SQLAlchemy persists users, organizations, roles, resource/action permissions and connector configuration, with PostgreSQL or local SQLite. GitHub, Jira, Slack and Confluence share registry/orchestration code. `NormalizedRecord`, the normalized ingestion pipeline and source-qualified IDs are adapter starting points. Existing Chroma and Neo4j writes serve retrieval. They lack a common bitemporal ledger, coverage certificate, policy epoch and transactional invalidation contract. |
| Authorization and APIs | `/api/search` and `/api/chat` gate access and scope Chroma by organization and configured connector. GitHub graph lookup uses repository IDs/URLs. Graph context needs a separate tenant/resource ACL review. The legacy `/knowledge/search` route lacks authentication and tenant scoping. Source and registered application metadata both confirm the finding. [Security handoff](docs/phase1-security-handoff.md) |
| Tests and configuration | Existing backend pytest coverage includes auth, connector routes and ingestion, scoped retrieval, chat, graph query construction, and Ollama transport behavior. Regression tests use isolated SQL/Chroma, with service and model inputs mocked where appropriate. The current requirements declare the Python dependencies. The configured interpreter link in `.venv` points to the previous checkout location, so this verification used the workspace Python 3.12 runtime with the existing `.venv` packages. |

M1.4 accepted all eight semantic decisions for controlled research. Production mapping sign-offs and the AT01 adapter and independent-oracle gates remain pending. [Semantic decisions](docs/m1-semantic-decisions.md) · [M1 query contract](docs/m1-query-contract.md)

## Evaluator audit and correctness

The entry point is `bind_query(payload)` followed by `evaluate(query, snapshot, authorization, can_read, requested_point=point)`. Ownership uses `Snapshot`. Issue templates use `IssueSnapshot`, and List and Count additionally pass the independently pinned `requested_mapping`. The query payload stays at version 1.

```json
{"template":"service_owners","template_version":1,"params":{"service_id":"registry:payments"}}
```

Binding returns a frozen, hashable query, or a `QueryBindingError` with `invalid_query` or `unsupported`. A caller must resolve a stable service ID before binding. Natural-language ambiguity and name lookup are outside this typed entry point. IDs and version identifiers are opaque strings and compare by exact spelling. The producer supplies source-qualified IDs, and the fact-version key additionally includes the tenant. `to_payload()` defines the query JSON round trip. Internal snapshots and results use immutable Python records with structural equality. Persistent fact and public result serialization remain integration contracts. A future API must project safe citations and avoid returning raw fact keys, resource IDs or policy diagnostics.

| Contract | Producer and guarantees |
| --- | --- |
| Fact versions and immutability | Both intervals are half-open, with `None` for infinity. Tests exercise late arrivals, retroactive closure and split intervals, open ends, UTC normalization, malformed inputs, frozen nested records and defensive copying. The evaluator collapses equal visible deliveries and rejects conflicts among visible versions. |
| Snapshot identity and coverage | The prior evaluator accepted a store point without an independent match or commit watermark. It now rejects mismatched valid instants or known epochs, requests/record boundaries beyond the captured watermark, and overlapping effective versions of one logical fact at the requested point. Disjoint correction slices and independent contradictory assertions remain valid. Coverage and the ledger view must still be certified by the store. The checks cannot detect a missing record, a falsely certified scope or a conflict at an unevaluated point. |
| Authorization and failures | Cross-tenant facts are excluded before policy lookups. Historical reads use current pinned permissions. Each result requires both fact and immutable source access. Tests cover provenance denial, partial and full revocation, outage, invalid policy decisions and certified empty results. Scope-bound coverage, policy pinning, atomic reads and dispatch-time revocation are trusted integration obligations. |
| Exact results | Stable `owner_id` order and all alternative witnesses ordered by tenant/fact/version. Include the requested point, snapshot identity and authorization context internally. Rows with different owner IDs survive even when they describe conflicting assertions. An empty exact result requires complete coverage and zero qualifying visible assignments. |
| Evaluation failures | `insufficient_data` covers missing coverage or unresolved effective ownership from visible observations. `unavailable` covers inconsistent commit metadata or policy decisions, including outages. Failures carry no rows or witness metadata. |

Let \(D_u(t,s,p)\) be the facts with \(t\) inside their valid interval and \(s\) inside their transaction interval, filtered to tenant \(u\) and by readable fact and provenance resources at current policy epoch \(p\). For trustworthy effective-time evidence and service ID \(x\), the result is \(\pi_{owner\_id}(\sigma_{service\_id=x}(D_u(t,s,p)))\) under set semantics. A single ownership assertion witnesses one output row. Assertions for the same owner are alternative witnesses, analogous to the additive derivations in positive relational provenance. [Green, Karvounarakis and Tannen, *Provenance Semirings*, §4](https://www.cs.ucdavis.edu/~green/papers/pods07.pdf)

```text
Require certified coverage and a matching, committed request point.
For each tenant and service candidate:
    Skip committed versions unknown at the request epoch or outside their valid interval.
    Require permission to read the fact and all required provenance at the current policy epoch.
    Check the visible version for conflicting keys, overlapping intervals or uncommitted metadata.
    Record matching observations as unresolved effective-time evidence.
    Otherwise append the witness to the bucket keyed by owner ID.
If policy failed or effective-time evidence is unresolved, return a failure without rows.
Emit sorted owner buckets with sorted witnesses.
```

Scanning ownership facts and checking visible version identities costs expected linear time plus policy lookups. Grouping and sorting retain each complete witness. For List and Count, both results derive from the same issue-ID groups. Resolver runtime depends on candidate join fanout and full witness cardinality. [Complexity for all four templates](docs/m1-exact-evaluator.md#complexity)

The correctness argument is conditional. Every emitted witness passed both temporal checks and both permission checks before projection, so each row has an authorized supporting fact. Under a complete and consistent snapshot, every qualifying fact is visited and enters exactly one group, so projection preserves every visible owner and every alternative derivation. A correction changes which version is known at a transaction epoch. Current permission still governs historical reads. Observation time alone cannot establish effective ownership. The reference evaluator conservatively withholds an exact result when a matching visible observation exists in the selected transaction snapshot, even when the observation timestamp differs from the requested valid time. These properties have hand-checked tests. Store consistency, policy pinning, revocation races, retention, and dispatch-time guarantees require integration evidence.

## Integration and milestone gate

- [Integration contracts for Arnold, Antony and Alen](docs/m1-integration.md)
- [M1.5 AT01 harness, branch evidence and team handoff](docs/m1-5-at01-readiness.md)
- [Baseline, fresh evaluator and future optimized experiment records](docs/reproducibility.md)
- [M1 acceptance checklist](docs/m1-acceptance.md)
