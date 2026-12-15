# Phase 2 security readiness · 14 December 2026

Antony's previously published branch was b6cd7b6d61143f84449db4b8113ee5948ffcc766. Development fast-forwarded to the reviewed integration at 1746c7671b89eb76d5f8f40161e32d471f50fb2b. The existing integration already included the fixed-point resolver, real SQLite fixture store and maintenance layer, independent D3 oracle, R8 session and strict fresh AT01 lanes. This work fixes a reproduced policy-persistence defect and closes unguarded product defaults. The public release and guarded research gates remain open.

## Verdicts

| Scope | Verdict | Evidence or outstanding decision |
|---|---|---|
| Standalone security | PASS WITH LIMITATIONS | Trusted tenant, local policy, fixed clocks and synchronized SQLite fixture authorities only. |
| Recurring permission generation | PASS | A→B→A and its inverse advance 1→2→3. Stale work, conflicting retries, rollback and legacy cursors covered. |
| Research integrity | PASS | All seven historical byte streams recovered against their original hashes. The unchanged integrity test passes. |
| A3 integration | PASS WITH LIMITATIONS | Fresh fixed-point evaluation, scoped native witnesses and internal release fence. Durable guarded reuse blocked. |
| Application security | PASS WITH LIMITATIONS | Backend suite passes. Demo-only knowledge access and stronger authentication defaults. Infrastructure and live authority unverified. |
| Guarded AT01 | BLOCKED | Five fresh lanes over 94 checkpoints. Production A1/A2, expiry, certified authority and guarded replay outstanding. |
| Formal M1 | BLOCKED | Joint acceptance, provenance and unresolved contracts. |
| Production exposure | BLOCKED | Common durable authority, source ACLs, transport, identity provisioning and deployment controls. |
| A4 | BLOCKED | Complete accepted guarded evidence, budgets and M1 dependencies. |

## CI resolution and verification

The original Ubuntu CI failure reproduced locally with 226 passes and one failure. Five JSON artifacts used uniform CRLF and both historical Python files used mixed line endings. Commit fe0aac3 restores all seven exact SHA-256 inputs. The [integrity investigation](phase2-integrity.md) gives the Git blobs, line ranges, checks and reproduction instructions.

| Verification after restoration | Actual outcome |
|---|---|
| Workflow command on clean python.org Python 3.13.2 | 227 research tests and 2,849 independent oracle tests passed using verify_team.py. |
| Complete research and integration selection on Python 3.14.3 | 603 passed, two opt-in live-model probes skipped. Its following oracle subprocess hit the known Homebrew sitecustomize test (2,848 passed, one failed). |
| Clean 3.13 expanded research environment | 603 passed, two live-model skips, followed by 2,849 oracle passes in the same verify_team.py --all run. An initial attempt pointed at a 3.14-only rpds extension. Giving the parent its matching python.org 3.13 site-packages first resolved collection. The isolated oracle child ignores PYTHONPATH. |
| Strict fresh AT01 and connector regressions | 29 passed with 94 checkpoints in each of five lanes. Includes recurring-state, legacy cursor, stale publisher and rollback cases. |
| Full backend | 175 passed, two dependency deprecation warnings. Includes three provider-specific credential-destination regressions. |
| Hosted frontend on 455da1a | All eight test files passed, 58 tests passed and one opt-in live indexed-search/model test skipped. Login, profile, connector lookup and logout used a real disposable FastAPI/SQLite demo. npm ci and the TypeScript/Vite production build passed. [Frontend run](https://github.com/AwesomeWiz/ekos/actions/runs/49225669745) |
| Hosted Ubuntu research on 455da1a | GitHub reported success for the unchanged TIDE workflow. [Research run](https://github.com/AwesomeWiz/ekos/actions/runs/49225669741) |

During review of S25, backend Jira, Confluence and Slack fallback tokens could be paired with an independently configured connector URL. The dispatcher now binds backend-provided credentials to the backend-configured provider URL and rejects a mismatch before constructing the client. Connector-specific tokens retain their existing destination handling. Tenant credential provisioning, secret storage and infrastructure egress controls remain separate production gates.

## Earlier verification record

| Lane | Historical baseline | Final evidence |
|---|---|---|
| Research and integration | 597 passed, one failed, two live-model probes skipped | 602 passed, one failed, two skipped with verify_team.py --all. Same frozen-input failure; skips require AEKOS_R4_LIVE=1 and installed models. |
| Fresh AT01 / connector / secure resolver / R8 | 40 passed on connector, secure resolver and team subset before edits | 54 passed on focused run including strict AT01 before the final legacy-cursor regression. The full run includes the additional regression and all five strict lanes. |
| Independent oracle | Homebrew runner 2,848 passed, one startup-isolation failure | 2,849 passed on clean python.org Python 3.13.2 using independent packets. |
| Backend | 169 passed | 172 passed, two third-party deprecation warnings. Temporary SQLite, test embeddings, explicit demo fixture. |
| Writer ordering | Original serial fixture reproduced 1,2,1 duplicate and ledger head 2 | Two spawned OS processes against one SQLite file with identical predecessor yielded one apply and one stale rejection. Independently restored database rejected the prior lineage. No multi-host claim. |
| Frontend and infrastructure | Dependency installation blocked by registry access and missing cached whatwg-url tarball | Frontend suite unverified. No ingress, production DB, provider, distributed delivery or live-model certification. |

An initial partial-suite run from the export had an additional Git provenance failure because GIT_DIR was relative and a subprocess changed directory. Re-running with absolute GIT_DIR and GIT_WORK_TREE removed that failure. The frozen hash failure persisted at that revision. The aggregate runner stops at research failure, so the independent oracle ran separately. Do not add focused-test totals to aggregate counts.

From a disposable checkout export, with ROOT set to the source checkout and STAGE to the export, the final commands were:

```sh
cd "$STAGE/backend"
env POSTGRES_URL="sqlite:///$STAGE/phase2-final.sqlite" PYTHONDONTWRITEBYTECODE=1 \
  "$ROOT/.venv/bin/python" -m pytest -q -p no:cacheprovider tests
cd "$STAGE"
env GIT_DIR="$STAGE/provenance.git" GIT_WORK_TREE="$STAGE" GIT_OBJECT_DIRECTORY="$ROOT/.git/objects" \
  PYTHONDONTWRITEBYTECODE=1 "$ROOT/.venv/bin/python" tide-research/verify_team.py --all
```

The export used a temporary Git metadata directory pointing at the integration revision. For a normal disposable clone run verify_team.py directly with its own Git metadata. See the independent interpreter and exact SHA-256 table in the [integrity investigation](phase2-integrity.md).

## Development and deployment decisions

* **Permission publication.** Commits 75ba772 and c030ea1 move policy and cursor publication into one writer transaction and require a full observation before trusting an old cursor. Scope, event identity, prefetch fences, migration and failure behavior are documented in the [authorization handoff](phase2-authorization-handoff.md).
* **Product controls.** Commit 2495783 removes the shared default signing key, fixes the algorithm to HS256, requires token expiry, verifies persisted membership, bounds login credentials, omits validation inputs from responses, and uses no-store on API responses. Unknown-user login performs a bcrypt check. Search, graph and chat require explicit demo mode pending certified object permissions. Development Neo4j ports bind to loopback.
* **Using the controlled demo.** Set AEKOS_DEMO_MODE=true only with a disposable database and synthetic indexes. Default startup creates tables without seeding accounts. Production configuration uses AEKOS_ENVIRONMENT=production and a high-entropy JWT_SECRET of at least 32 bytes. Development's ephemeral key changes across restarts or workers. Existing databases retain their rows. Disable or rotate old demo accounts before reuse. Provision roles and identities through a trusted process. No migration ran against existing data.
* **Trust limits.** Connector permissions on a service account do not certify a user's access. Live GitHub/Jira, D4 originals and derivatives, immutable locators, delayed dispatch and multi-host authorization remain blocked. Review the [threat model and 26-control matrix](security-threat-model.md) for the 20 requested categories and deployment evidence.

## Remaining work by owner

| Owner | Next deliverable and acceptance condition |
|---|---|
| Antony | Bind product identity and A3 dispatch to an approved common authority. Add all-template guarded replay, grant-induced rows, witness changes and NOW expiry once inputs are certified. Maintain the hosted frontend verification and test the opt-in live indexed-search scenario when a suitable dataset and model are available. |
| Arnold | Supply effective ACL coverage, source-to-local identity, lineage rotation on physical restore, fenced A2 installation/invalidation and durable immutable release/recovery. Exercise old workers and concurrent writers across actual serving processes. |
| Alen | Supply production A1 and complete proof/guard interchange, independent v2 policy judgments, D4 original/derivative lineage and locator contract. Preserve independent oracle and v1 labels. |
| Abhishikth | Confirm C-08, P-14/P-17 and registry with owners. Exercise R8 buffered and delayed dispatch against durable seal. Review recovered measurement provenance and record joint gate decisions. |
| Infrastructure | Provision keys, identity bootstrap/MFA, rate limits, ingress framing, private egress, storage isolation, backup rehearsal, advisory scan and deployment-level acceptance. |

The local npm cache lacked whatwg-url 16.0.1, and an approved registry retry returned ENOTFOUND. A GitHub-hosted Ubuntu job installed the unchanged lockfile and exposed a separate clean-checkout defect: chat imported an untracked demoData module. Commit 1a6f545 removed the unused sample entity component and kept suggested prompts with their consumer. The hosted production TypeScript/Vite build passed. [First passing frontend run](https://github.com/AwesomeWiz/ekos/actions/runs/49225528211) · [Passing TIDE research workflow](https://github.com/AwesomeWiz/ekos/actions/runs/49225528265)

The next integration milestone is a joint C-08/C-17 fixture with a complete A1 bundle, an A2-fenced change and an independently judged A3 release on the same tenant and lineage. Guarded AT01, formal M1 and A4 require separate evidence and owner decisions. Branch history and final publication are available on [antony-phase-2](https://github.com/AwesomeWiz/ekos/tree/antony-phase-2).
