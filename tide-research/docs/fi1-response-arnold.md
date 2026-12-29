# FI-1 response: final temporal, document and enterprise data integration

Arnold, 30 December 2026. Responds to the FI-1 final integration audit and to "AEKOS: Final temporal, document and enterprise data integration".

Nothing here is a team approval. Production A1, guarded A3 and A4 stay disabled. The independent Oracle, the frozen AT01 fixtures, the four provisional C-09 guards, P-14, P-17 and the A1-M0 r2 decisions are untouched (`git diff b588b68 -- tide-oracle tide-research/tests/fixtures frontend` is empty).

## 1. Branch and commits

| Item | Value |
|---|---|
| Branch | `feature/arnold-final-integration`, a new branch (no other member's branch or `main` modified) |
| Base | Abhishikth's productization publication `b588b68b3618c3c247ad9506e3a5b631cc409411` |
| Carried forward | My eleven commits the productization squash did not include, as cherry-picks: `cd75724` graph frontier fix; `2b930c8` WS3/WS4 (incl. migration 0008); `18cfaf9` WS2; `551eeb3` decisions and C-17 guide; `819272f`/`b53dda8` document extraction v1; `7db4b7e`/`b8d7b33`/`d23e97a` M3/M4 coverage registry; `830848a`/`4a45e16` geometry 1.1.0 |
| Conflicts resolved | Two. (1) `phase2-closure-arnold.md`, which the squash omitted: my version kept. (2) `.github/workflows/tide.yml`: union of the team's `jsonschema` pin and my `requirements-extraction.txt` install. |
| Corrective commits | `38237b5` Q-C1/C-02, then this publication commit (0010, durable document publication, live pilot, this response) |

## 2. FI-1 blockers: status

| FI-1 item | Status | Evidence |
|---|---|---|
| **Q-C1 source-qualified coverage** | **Implemented; corrective regressions pass; ratification pending** (Abhishikth, Antony) | [fi1-qc1-c02-corrective-arnold.md](fi1-qc1-c02-corrective-arnold.md). Both unsafe characterizations inverted. 14 Q-C1/C-02 regressions. Graph-to-reader parity on random mixed-source states. Mutation 4/4 (+2 for 0010). |
| **C-02 immutable source namespaces and cross-instance identity** | **Implemented** (0009 `fact_owners`, 0010 `fact_assertions`) | Cross-instance fact-id reuse refused, even with identical bytes. Reconciliation never reaches another instance's or sibling scope's facts. Characterization inverted. Pre-0009 facts with no observation have no owner (§6). |
| **Genuine source publication and native witness reconstruction** | **Provider leg LIVE; V3 admission BLOCKED** on the certified ACL issuer (Antony) | §4. Real GitHub API through the existing adapter: idempotent replay, source-qualified certification, fresh B0. The V3 `run_fresh` gate correctly returns `unavailable` without a certified ACL certificate. |
| **Durable document identities and revision handling** | **Implemented** (`DocumentStore.publish`, `withdraw_revision`, store epoch) | [document-evidence-interface-v1.md §9](document-evidence-interface-v1.md). 10 tests: compare-and-swap create/replace/withdraw, stale prior, digest mismatch, over-budget, incomplete rollback, idempotent replay, locator parity with `ingest`, tenant independence. Mutation 2/2. |
| **Production A1 ownership confirmation** | **Not confirmed. Request drafted (§7).** Not treated as final. | The M3 record shows in-principle support only. No implementation started. |

## 3. Regression results

All runs on CPython 3.13.1. `jsonschema` came from the existing backend environment; no package was installed.

| Run | Result |
|---|---|
| Default suite, working tree | **566 passed, 5 skipped** (optional Neo4j, external models) |
| `verify_team.py` strict, byte-exact LF export (`git -c core.autocrlf=false archive`): research stage with AT01 through `real_store`, the SQLite ledger with these changes | **570 passed, 1 skipped** (Neo4j driver absent), exit 0 |
| `verify_team.py` independent Oracle (frozen 94 neutral checkpoints) | **3,241 passed** |
| Mutation checks (Q-C1/C-02 4, 0010 2, publication 2) | 8/8 caught |

At `38237b5` the strict gate gave 558 passed, 1 skipped, and Oracle 3,241 passed.

A Windows `core.autocrlf=true` checkout, or a `git archive` made under it, rewrites the frozen fixture bytes and fails the Oracle digest check. Use an LF export. No fixture was changed.

## 4. Live GitHub to TIDE pilot (genuine provider data)

Command, from `tide-research`:

```
python -m benchmarks.live_ingestion.github_tide --anonymous --repo AwesomeWiz/ekos --output <new private dir>
```

The manifest is kept outside the repository and holds no provider content.

### Run 1: `AwesomeWiz/ekos`

**Ingestion**

- Native id 1372859427, public, unauthenticated by explicit `--anonymous`.
- 24 API requests, 466 KB.
- 44 facts: 35 `commit_with_author`, 4 `author`, 10 `issue` records (all 10 are pull requests). All 44 are owned by `github:public`.

**Sync timings**

| Pass | Requests | Applied | Time |
|---|---|---|---|
| Initial reconcile | 12 | 44 | 2.8 s |
| **Replay reconcile** | 8 | **0** (idempotent) | 1.6 s |
| Incremental sync | 3 | 39 events accepted, **0 new versions** (all versions equal open versions) | 1.0 s |

**Footprint:** peak Python memory 7.1 MiB; ledger 336 KB.

**Q-C1 certification:** `issue/<repository token>`, `commit_with_author/*`, `author/*` and `resolves/*` are each certified. Each `required` entry is exactly `github:public / repository-1372859427 / <partition> / covering`, and freshness is tracked.

**Fresh B0 evaluation:** `open_high_priority` and `count_open_high_priority` return **`insufficient_data`**. This is correct: no priority source is configured, so priority is `UNSUPPORTED`. `issue_resolvers` was not run, because the repository has no issues, only pull requests.

**V3 `run_fresh`:** **`unavailable`**. No certified ACL certificate exists for the live scope. It was neither minted nor bypassed.

### Run 2: declared priority mapping

Not yet run. The anonymous GitHub rate limit was exhausted at publication time. Command: `--priority-label priority:high`, which publishes a declared operator workflow mapping for the priority label. It will be reported separately, with its manifest.

### Not done

- **Up to 10,000 commits across 10 public repositories:** NOT RUN. The `GITHUB_TOKEN` in `backend/.env` now returns `401 Bad credentials`, and anonymous access allows 60 requests per hour. The pilot accepts several `--repo` arguments. It needs a valid fine-grained public-read token, plus a pagination cap or commit sampling decision for 10,000 commits.
- **Slack, Jira, Confluence:** BLOCKED. There are no credentials and no approved access scope. Slack needs Alen's previously configured workspace. Nothing was simulated.
- **Independently sourced licensed PDFs:** NOT DONE. No licence-cleared corpus has been selected. The guide-review PDFs are generated and labelled; they are not independent.

## 5. Backend integration interfaces (exact)

| Interface | Module | Contract |
|---|---|---|
| Source-qualified certification | `tide.store.ReadView.certify(relation, key, point, sources=None)`, `.certification(...)` gives `Certification.required/unproven: tuple[RequiredPartition]` | `RequiredPartition(source_instance, scope_id, relation, partition_key, role in {covering, frontier, direct, unregistered})`. Pass `sources=` from a trusted publisher binding only, never from hits. |
| Pure rule (for V3 and the graph) | `tide.store.required_partitions`, `certificates_for`, `proven` | Deterministic. Same rows give the same answer in `ReadView` and `TemporalGraph`. |
| Cross-instance identity | `tide.maintenance.Maintenance` (`fact_owners`, `fact_assertions`) | `LedgerIntegrityError` on cross-instance fact-id reuse. |
| Durable documents | `document_extraction.DocumentStore.publish`, `withdraw_revision`, `epoch`; `PublicationReceipt`, `PublicationRefused.reason` | Interface §9. |
| Live provider sync receipt | `benchmarks.live_ingestion.github_tide` manifest | Per repository: native id, scope, token, sync passes (requests, applied, ms), certification, fresh results, V3 gate status. Globally: requests, bytes, fact counts, owners, id digests. |

## 6. Remaining shared-contract decisions

| Decision | Owners | My proposal |
|---|---|---|
| Ratify the Q-C1 rule, especially source-qualified keys naming their instance by token prefix | Abhishikth, Antony | The token shape `<system>:<instance>:<kind>:<native>`, with `source_instance = <system>:<instance>`, must become an explicit registry field before production. |
| Q-C2 to Q-C5: certificate identity with mapping, generation and authority lineage | Abhishikth, Antony | As in `tide/coverage_registry.py` (proposal v0) |
| C-02 ownership of legacy facts with no observation | Arnold, with review | A one-off operator attestation per live ledger |
| **K-1** shared C-14 codec (new tag, Unicode, offset, selector and publisher parity vectors) | All four | I'm the proposed codec lead (M3 record), **pending confirmation** |
| **S-1** fact-carried dependencies; `required_resources` unchanged in pure types | Antony, Arnold | Deep-contributor revocation and alternative-proof revalidation tests first |
| **N-1** publisher and upstream lineage rotation on replacement | Antony, Arnold | Deferred (trigger 3). An identical ACL from a replacement publisher must invalidate observations, seals and claims. |
| **R-6** compiler and schema metadata checked at install, reuse and release | Arnold, Antony, Abhishikth | Compiler rotation during evaluation; reopen a prior store |
| P-14, P-17, C-09 guards | All four | Keep all four guards. No narrowing. |
| Document permissions, publication and release | Antony | `publish` is a privileged pipeline operation. A document authorization service binds recipient, revision and contributor chain. |
| Geometry locators (four pages lacked complete mappings) and the earlier 0/14 diagram-transfer result | Arnold, Antony | Not reinvestigated in this pass. The 0/14 result stays historical evidence. No verified diagram reasoning is claimed. |

## 7. Coordination requests (drafted; to be sent by Arnold)

- **Alen (production A1 ownership):** please confirm or decline the M3 reassignment, with me as implementation lead for production A1 and the shared codec, and you keeping your approval seats. Also confirm independent Oracle maintenance and reviewer separation. I won't start production A1 until you, Abhishikth and Antony confirm. Separately: the Slack workspace and approved access scope for genuine ingestion.
- **Antony:**
  - (a) review the Q-C1/C-02 rule;
  - (b) the certified ACL issuer for live GitHub scopes, which is the only gate between the live provider leg and V3 `run_fresh`;
  - (c) the document authorization service for `publish` and `withdraw`;
  - (d) S-1, N-1 and R-6 scheduling;
  - (e) the earlier finding that `POST /api/connectors` stores tokens in plain text.
- **Abhishikth:**
  - (a) review the cherry-pick integration and the `test_durable_fresh` migration count (now 11);
  - (b) the source-qualified key convention;
  - (c) the typed selected-resource reference for compiler partitions (`sources=`);
  - (d) the benchmark adapter shape for the ingestion manifest.

## 8. Benchmarking responsibilities (Priority 4)

| Experiment | Status |
|---|---|
| Enterprise ingestion measurements | **Partially delivered** for one live repository: actual record counts, API requests and bytes, sync duration per pass, incremental cost, ledger size, peak Python memory. Not yet: CPU time, vector and graph storage, failure recovery under injected faults, multi-repository scale. |
| Temporal comparison (static, refreshed, fresh bitemporal, qualified TIDE, selective maintenance) with Oracle expectations | **NOT RUN.** It needs Abhishikth's common harness interface. The existing A2 and differential suites remain the correctness basis. |
| Document experiments (text, table-cell and locator accuracy; latency, memory) | The existing measured corpus results (geometry qualification, 4a45e16) carry forward. Diagram node and edge precision/recall and direction accuracy: **NOT MEASURED**, because they need independent identity-level labels (Alen). No candidate reconstruction is claimed as verified. |

## 9. GO / NO-GO

| Capability | Verdict |
|---|---|
| Q-C1/C-02 corrected ledger for isolated and controlled use | **GO for integration review**. NO-GO for production until ratified. |
| Durable document publication (compare-and-swap) in the store | **GO for integration review**. NO-GO for user-facing publication until Antony's document authorization exists. |
| Live GitHub to TIDE ledger to fresh B0 | **GO for controlled research** (public data, controlled read policy) |
| Live GitHub to V3 release | **NO-GO**: the certified ACL issuer is missing. Fails closed as designed. |
| Multi-repository and 10,000-commit GitHub collection | **NO-GO**: no valid token |
| Slack, Jira, Confluence | **NO-GO**: no credentials or approved scope |
| Production A1, guarded A3, A4 | **NO-GO**: not touched |
