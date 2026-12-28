# FI-2 controlled integration baseline · 28 December 2026

**GO for isolated FI-3 implementation and tests. NO-GO for genuine V3 answers, verified cross-source absence, production or a shared merge.** Two ledger defects reproduced. No new authorization, provider calls, publication, migration of existing stores or research work. All changes remain unstaged in D:\PROJECTS\EKOS\final-integration on feature/abhishikth-final-integration. HEAD is P.

## Freeze and provenance

Read the complete local ../docs/FI-1-readiness.md from the worktree root (SHA-256 0b66d729fdd81219622b1a8c7aeac53cfe9721e40646b911182e92221a573bdb). Refreshed origin heads before freezing, checked 25 advertised heads and found no newer contributor revision for these lines. No contributor checkout or branch merge. Historical CI recorded in FI-1 does not qualify the combined tree.

|Pin|Branch|Commit|
|---|---|---|
|P|feature/abhishikth-phase2-productization|b588b68b3618c3c247ad9506e3a5b631cc409411|
|R|feature/abhishikth-phase2-research-benchmarking|a2535e4e18c0c251f2651a62499ced581d8dfd81|
|D|feature/arnold-contract-temporal-integration|d23e97a98b4dda9fb4b55f9a4efa1b42e4b07de2|
|G|feature/arnold-diagram-geometry|4a45e1624f8b9f467373298aa8a5179b4220b4b2|
|E|feature/arnold-document-extraction|b53dda861addd69ba95ba8a9bae6f2188396bb72|
|T|antony-phase-2|c9b6117af5ead71fd25396830b5bacd7dc4cea60|
|A|feature/alen-production-a1|32b7b686864a2c889c3bd6d6a91c9eaa1511cb09|
|O|feature/alen-independent-tide-oracle|74378ffb45f91ba9e4a52a88b96526e906f4d46f|

[File ledger](ledger.csv) records each contributor delta from its merge base with P, including base, P and topic blob IDs. 317 rows across 170 distinct paths. Overlap among D, E and G counts once per pin. 122 identical, 39 safe additive, 40 divergent, 64 pending approval, 8 blocked, 44 deferred with parent features. These are review dispositions, not counts of files copied. A blank blob means absent. P-only changes such as the release binding migration require separate checks. [reconcile.py](reconcile.py) verifies the ledger, API signatures and key protected paths against local Git objects. It is a baseline check against P before staging. No semantic equivalence inferred from a signature alone.

## Decisions and changes

- G supplies 18 files, including the in-tree document_extraction package, its optional requirements, interfaces and generated test corpus. start-backend.cmd drops the old external upstream source fallback. backend/tests/conftest.py adds only the test corpus lookup path. No changes to attachment limits, UI, publishing or OCR. E is an earlier reference. No durable ingestion enabled.
- D supplies an unwired coverage registry and adapted tests. P lacks D Maintenance.publish_mapping. A trial of D's multi-source suite encountered nine API setup errors. Its focused C-02 case is adapted separately. No D ledger writer, compiler or release replacement. A supplies ten manifest-verified review files and no production compiler.
- T supplies backend/services/certified_projection.py and eight adapted preflight cases. The helper assumes complete trusted provenance. It is unmounted. P lacks T publication_predecessor. Importing the pilot or controlled ACL synchronizer without its authority contract and dedicated ledger is blocked. P and T have identical release.py, guarded.py, durable_fresh.py and fresh_query_service.py. D lacks P's _bound, binding at seal and recipient at claim. Retain P's transaction recheck at single-host claim immediately before dispatch. No remote revocation atomicity, recall or distributed exactly-once guarantee.
- backend/api/workspace.py reports the current administrator's GitHub scope and selected chat path after the existing connectors-read and development admission checks. Closed, fixture-only, missing or present scope and unbound or unverified provider states grant no access. No connector IDs or counts. frontend/src/pages/Operations.tsx and services/api.ts expose this information without styling or composer changes. A scope cannot establish indexing or certified V3 availability.
- Protected baseline includes Oracle tree 1167969742e1bec903616c93435907cc642e99c1 and frozen fixture tree de47e61b8e2826c5926414aba175f0f812c8066a. O matches P. R remains reference only. No historical benchmark edits. Keep C-09 project_id=P, project_id=<unscoped>, @time_basis=observed and issue.*. P-14 and P-17 remain open. Production A1, guarded A3 and A4 remain disabled.

## Data and migration boundaries

The disposable app created organizations, users, roles, permissions, connectors, connector_configurations, github_source_projections and github_source_projection_grants through the existing ORM. No app schema delta. No PostgreSQL, Chroma or Neo4j migration attempted.

**FI-1 correction.** P and T include 0006_release_binding.sql. D lacks it. Preserve both P 0006 files and 0007 with full filenames. [Migration inventory and results](migrations.txt) gives SHA-256 checksums. [rehearse.py](rehearse.py) backed up populated synthetic SQLite, injected a fault, verified rollback and applied only D 0008 on top of eight P scripts inside a temporary directory. 29 to 32 tables, adding source_observation_tickets, source_observations and scope_freshness. Existing scope rows gained NULL observed_since. Verified row preservation, authorization_binding, foreign keys, integrity, replay, checksum drift rejection, clean-install schema parity and restoration from backup. No downgrade SQL or operational clearance. Do not infer coverage for historical NULLs. A live transition needs identity collision review and matched observation, tombstone, writer and freshness logic.

## Verification

|Run|Result and scope|
|---|---|
|Backend|First run 239 passed, 5 skipped, 2 PDF test failures due to missing document_corpus path. After correction and inclusion of projection cases, full rerun 249 passed, 5 skipped. Final permission tightening separately exercised in 16 passing focused tests including one new denial case. Do not sum overlapping runs.|
|Research verify_team.py --all|990 passed, 7 skipped, 2 strict expected failures. Includes strict fresh AT01, 94 checkpoints across five lanes, 470 comparisons. No guarded acceptance.|
|Independent Oracle|3,241 passed, also repeated with no research package on the independent import path. Count once.|
|Frontend|68 passed, 2 skipped. Production build passed. No live browser or authenticated provider claim.|
|Health|Temporary loopback Uvicorn returned online, allowed CORS preflight from http://127.0.0.1:5174 and denied unauthenticated operations, attachment limits and graph. Verified in-tree PDF import. Server shut down.|
|Private review|start-backend.py --review-v3 --check refused missing approved binding. Neither backend/.local-workspace/review.json nor account.db present. No copying or seeding. Frontend launcher targets 5174/login and API 8002. No signed-in persistent app running from FI-2.|

Live model, embedding and disposable Neo4j tests were skipped. No provider certification. See backend/tests/test_fi2_readiness.py for tenant, publication replacement, revocation, unreadable administrator, ungranted user and fixture isolation. test_fi2_projection.py covers missing, endpoint, document, revision, projection, connector and principal mismatches. TR means tide-research. TR/tests/test_durable_fresh.py covers incomplete evidence, concurrent claims, recipient, expiry, policy rotation and restart. test_guarded_release.py checks recipient recovery. test_team_differential.py retains membership and race cases.

**Red gates.** Explicit --runxfail produced two failures. Q-C1, a CSV wildcard certified an uncovered SQL ownership query as exact empty. C-02, a second Jira instance closed the first instance's still-current issue-1. The strict xfail tests match only those specific exceptions. A separate characterization records rejection of a second unscoped partition. None of these outcomes qualifies multi-source operation.

## Local replay

Use a clean Python 3.12 environment with [requirements.txt](requirements.txt), Node and the committed frontend lockfile. Validated locally with CPython 3.12.14, pytest 9.1.1, FastAPI 0.141.1, SQLAlchemy 2.1.0, jsonschema 4.26.0 and all five exact extraction pins. This run reused installed parent packages and optional vendor dependencies, without a fresh online dependency resolution. Run from the integration root in a disposable development shell with no provider variables or .env.

~~~powershell
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'
$env:PYTHONDONTWRITEBYTECODE='1'
$env:POSTGRES_URL='sqlite:///:memory:'
$env:JWT_SECRET=[guid]::NewGuid().ToString('N')
$env:AEKOS_ENVIRONMENT='development'
$env:AEKOS_DEMO_MODE='false'
$env:AEKOS_KNOWLEDGE_V3='false'
$env:AEKOS_CONTROLLED_CONVERSATION='false'
$env:HF_HUB_OFFLINE='1'
$env:TRANSFORMERS_OFFLINE='1'
python docs/fi2/reconcile.py
python docs/fi2/rehearse.py
python docs/fi2/smoke.py
Push-Location tide-research
python verify_team.py --all
# Expect two failures until the contracts are fixed
python -m pytest -q -p no:cacheprovider --runxfail tests/test_fi2_identity.py tests/test_coverage_registry.py::test_foreign_coverage_must_not_prove_empty
Pop-Location
$env:PYTHONPATH=(Resolve-Path tide-research).Path
Push-Location backend
python -m pytest -q -rs -p no:cacheprovider tests
Pop-Location
Push-Location frontend
npm.cmd ci --offline --ignore-scripts --no-audit --no-fund
npm.cmd test -- --maxWorkers=1
npm.cmd run build
Pop-Location
~~~

Offline npm requires a warm cache. The smoke test is disposable. The private launcher needs separate authorized provisioning per docs/local-v3-review.md and uses a fixture provider. Do not repurpose it for genuine source execution.

## Provider inventory and shortest path

Root feature/abhishikth-provider-qualification at 0244412799e7ae0f036c8c2f4057f90ce82ec5f8 retains backend/connectors/slack/client.py, connector.py and backend/tests/test_slack_connector.py modifications (+197/-171). Keep cursor pagination, repeated cursor rejection, Retry-After, workspace/channel checks, bounded windows and thread revisits for later controlled review. No Slack workspace or channel approval. Local backend/qualification contains atlassian.py, documents.py, github.py, transport.py, vectors.py and seven JSON artifacts (apache, click, documents, github, pilot, spaces, vectors). Guide and review materials stay local. Reuse sampling, metering and consistency checks only after review. Prior counts and incomplete runs cannot establish current coverage. No data, scripts, local settings or credentials transferred.

1. Obtain an approved isolated development profile and one delegated read-only repository, tenant and recipient. Reuse backend/api/connectors.py and backend/services/connector_orchestration_service.py. Verify canonical repository ID and immutable instance before ingesting.
2. Reconcile every native resource, revision, vector, graph edge and citation to the current publication. Use backend/services/source_access.py for an explicitly approved, unexpired exact scope. Never transfer grants on resync.
3. Require Antony's certified issuer and contributor closure before wiring a genuine provider into TR/intelligence/eligible_snapshot.py and backend/services/knowledge_chat.py. Share one authorized inventory across suggestions, search, graph and fresh chat. No fixture substitution. Restrict demonstration to supported positive source evidence and withhold incomplete negatives. Resolve any affected identity and coverage gates first.
4. Prove a cited answer, denied peer, revoked nested contributor, changed publication and concurrent withdrawal through recipient-bound claim. Reject stale responses and alternate paths. No production activation.

[Exact owner requests, dependencies and acceptance evidence](handover.md).
