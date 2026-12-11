# M1.5 · AT01 integration readiness

**Full M1 and AT01 remain open. M2 is not authorized.** The frozen evaluator and its four templates remain unchanged. The new harness can execute fresh comparisons over hand labels and replay prefixes. Production sign-offs, integration and the independent oracle remain separate acceptance evidence. [Checklist](m1-acceptance.md) · [Approval register](m1-5-approval-register.md)

## Refreshed team progress

The checked-out branch is `abhishikth-phase-2` at `5bb0d6061916a60c088e8611e6c739add5691467`, equal to the refreshed remote tip. The direct fetch could not write `.git/FETCH_HEAD` in this workspace. A sandboxed fetch to a scratch bare repository could not reach GitHub. Fetching there with the network permission available through automatic review succeeded. This left the current checkout and configured remote-tracking refs untouched. The remote inventory is limited to the refs accessible to this fetch on 10 December 2026.

| Member | Ref and exact fetched SHA | Finding and compatibility |
| --- | --- | --- |
| Abhishikth | `origin/abhishikth-phase-2` `5bb0d6061916a60c088e8611e6c739add5691467` | Pushed four-template evaluator, synthetic tests and proposed r2/shared interfaces. This is B0. M1.5 adds tests and documents in the workspace. |
| Arnold | `origin/50-percent-arnold` `400274fdfff087245a442957cc849182f2bec731` and `origin/backend` `e0f283537b4293199c4b2f7f08eacfe2d58ff35a` | The named branch is the Phase 1 milestone line. The backend branch supplies existing app APIs, authentication and models. Both predate the Phase 2 TIDE read adapter, coverage certificate, mapping ledger and join replay contract. |
| Antony | No separate Antony Phase 2 ref found. `origin/thirty-percent` `51fc206e00b574307baf0946bd410730cdb8feaf` is the inspected Antony-authored Phase 1 ingestion tip. | Existing Neo4j GitHub ingestion supplies Phase 1 graph data. It does not furnish a pinned tenant resource/provenance policy view or a dispatch seal. The production policy lane awaits a Phase 2 adapter or a specific shareable ref. |
| Alen | `origin/alen-phase-2` `01c79be002482911584753aad4b7839f8724b19b` | Branch adds the reviewed r2 draft and the same two specification blobs. This is compatible as design input with M1.4 plus the reviewed amendments. No new executable oracle, fixture reader or A1 code was available on that branch. |

Ref inspection commands were `git --git-dir=<scratch> for-each-ref`, `git --git-dir=<scratch> diff --name-status origin/main...origin/<branch>` and `git --git-dir=<scratch> ls-tree -r --name-only origin/<branch>`. The successful fetch used `git --git-dir=<scratch> fetch --no-tags --no-write-fetch-head <origin-url> '+refs/heads/*:refs/remotes/origin/*'`. No isolated execution of a real team component was possible because the required implementations were absent from the inspected refs.

## Harness coverage and adapter entry points

The master’s AT01/R01 row requires all four templates to agree with an independent oracle across insert, delete, move, empty-result insertion, join changes, future boundary, correction, and grants/revokes, with no stale exact hits. TIDE v1.0 §10 calls for a fresh independent comparison at every step and exercises alternative support, out-of-order events and recovery. The M1.5 harness executes B0 at recorded checkpoints, including those mutation categories and all previous hand labels. It carries **63 existing comparisons and 31 added replay comparisons**, for **94** total. The replay cases include issue cardinality 2→3, a move filling a certified empty project, deletion, revocation/restoration, a retroactive correction under old/new known epochs, future-effective activation, and an author fact joining before a provenance revoke. They use normalized fixture-supplied version images and fresh reads. Real crash/replay, concurrent policy release, AT01 oracle agreement and stale-hit detection still require real components and the appropriate later guarded test. [Master §16](../../docs/phase%202/AEKOS_Phase2_Master_Technical_Specification_v2.0.docx) · [TIDE §10 and §13](../../docs/phase%202/TIDE_Technical_Research_Specification_v1.0.docx) · [New replay fixtures](../tests/fixtures/at01-replay-v1.json)

The harness sends each adapter a fresh copy of a plain JSON packet with the approved versioned query, tenant and principal, known and committed epochs, UTC valid instant, requested policy epoch, coverage expectation, optional scope-bound mapping manifest, seed fact images, optional per-case extra facts, and events up to the checkpoint. For synthetic replay, `version_images` contain already-normalized full images at each commit. The synthetic reader does not derive source lifecycle events. Real readers should apply/test whatever authoritative replay their adapter certifies, and must state when they preload images instead. No expected row or outcome labels are sent to readers, policy code or the oracle.

| Component | Configuration and adapter boundary |
| --- | --- |
| Arnold’s store bridge | `TIDE_AT01_STORE=module:callable`, available from an isolated test environment. It accepts one neutral checkpoint packet and returns `Snapshot`, `IssueSnapshot`, or `EvaluationFailure`. It certifies coverage and tenant, bound query, point, committed watermark and mapping manifest against a consistent read. Exact evidence must carry the same physical snapshot ID as the store view. Keep transient state isolated per checkpoint or replay stream, using synthetic data. |
| Antony’s policy bridge | `TIDE_AT01_POLICY=module:callable`. It accepts one packet and returns `(AuthorizationContext, ReadPolicy)` or `EvaluationFailure`. The pin must match subject, tenant and epoch. Policy for an unlisted resource defaults to deny. A fixture with a missing policy view must fail closed. The lane verifies pin/evidence consistency and does not substitute for a real dispatch-race test. |
| Alen’s independent oracle | `TIDE_AT01_ORACLE=<path-to-standalone-python-entrypoint>`. Invoked with `sys.executable -I` and a batch JSON stdin. The script writes one JSON object to stdout keyed by checkpoint ID. Each value is `{"result": <canonical result>, "context": <exact-context or null>}`. Implement parsing, lifecycle semantics and policy independently. Acceptance still requires review of the imports and logic. |

Canonical results match the hand-label schema. Failures have `status` only. Exact List, Ownership and Resolvers carry sorted rows and complete ordered witnesses. Exact Count carries `visible_count` and `evidence`. A fact reference is `[tenant, fact_id, fact_version, source_id, source_version]`. For an atom with additional sources, append a sixth field with their sorted `[source_id, version]` pairs. List wraps each fact reference in a one-atom witness, while a resolver witness has four atoms in relation order. Exact oracle context is `{tenant, principal_id, valid_at, known_epoch, policy_epoch, snapshot_label, mapping}`. `valid_at` is normalized UTC with offset. `mapping` is `null` or `{revision, digest}` from the pinned manifest. `snapshot_label` identifies the logical fixture checkpoint. The harness validates each B0 result’s physical snapshot stamp independently. The comparator checks exact structure and canonical ordering, including count type and provenance contents. [Harness](../tests/at01_harness.py) · [Matrix tests](../tests/test_at01_integration.py)

### Execution

From the checkout root, run in the research pytest environment. Install or expose only explicitly reviewed test adapters on that environment’s import path and keep their stores in disposable fixture deployments. Configured adapters fail visibly if they cannot load or return incompatible results. Set `TIDE_AT01_STRICT=1` in an acceptance run to fail if a required integration is missing. With both real adapters configured, the oracle run compares against real-store/real-policy B0. Otherwise the oracle run compares against synthetic B0.

```powershell
python -m pytest -q -s -rs --strict-config --strict-markers tide-research/tests/test_at01_integration.py
python -m pytest -q -rs --strict-config --strict-markers tide-research/tests
```

The workspace used the local Python 3.12 executable at `.runtime/python/cpython-3.12.14-windows-x86_64-none/python.exe` with `PYTHONPATH` set to `.venv/Lib/site-packages`. Test cache overrides were `-o cache_dir=.pytest_cache/m15-at01` for the matrix and `-o cache_dir=.pytest_cache/m15-tide` for the full research suite. The backend run used `python -m pytest -q backend/tests -o cache_dir=.pytest_cache/phase1 --basetemp=<unique-test-root>` with a disposable SQLite `POSTGRES_URL` and a test-only JWT signing key.

| Lane | Actual result | Evidence or blocker |
| --- | --- | --- |
| Synthetic store and synthetic policy | **Passed** | 94 B0 checkpoint comparisons with frozen hand labels and snapshot/mapping/policy checks |
| Real store and synthetic policy | **Skipped, blocked** | Arnold’s compatible TIDE ledger/read adapter unavailable |
| Synthetic store and real policy | **Skipped, blocked** | Antony’s compatible pinned policy adapter unavailable |
| Real store and real policy | **Skipped, blocked** | Both real adapters unavailable |
| Independent oracle comparison | **Skipped, blocked** | Alen’s independent oracle unavailable. A comparator mismatch probe verifies transport and detection only. |

The matrix command returned **5 passed, 4 skipped**. Four passing unit probes check wrong policy/store stamps, lost witnesses, rejection of a deliberately wrong oracle response and independent input copies. The full research suite returned **111 passed, 4 skipped**. Backend returned **166 passed**, with the existing Starlette/httpx deprecation warning. `git diff 8bf84f9 --exit-code -- backend frontend docker` confirmed baseline parity. With `TIDE_AT01_STRICT=1`, an intentional `pytest -q tide-research/tests/test_at01_integration.py -k 'independent-oracle' -o cache_dir=.pytest_cache/m15-strict` exited 1 because the oracle was unconfigured. This verifies the acceptance gate fails closed. The actual AT01 result remains blocked.

## Remaining work by dependency

| Classification | Work or handoff |
| --- | --- |
| Independently executable | Completed the proposed review packets, neutral fixture inputs, five-lane harness, fresh mutation labels and compatibility checks in this turn. No known standalone code change now gates M1 within Abhishikth’s ownership. Harness/contract fixes can proceed when real runs expose an issue. |
| Awaiting architecture approval | Record team approval of the shared contract and source-owner approval of production mappings and event authority. Resolve O-23 production role/dispatch details. Approve O-9 storage/limit design before guarded work. |
| Awaiting Arnold | Supply the real temporal, coverage, source and mapping reader. Demonstrate atomic snapshots and replay failure recovery with the fixture bridge and concurrent adapter tests. |
| Awaiting Antony | Supply the real pinned resource/provenance policy bridge, current-policy lineage and authorized dispatch/revocation tests. Review the role and cross-principal proposal. |
| Awaiting Alen | Supply the independent oracle and parser, with independently reviewed ACL semantics. Expand differential evidence, including independently generated and adversarial cases. |
| Blocked until AT01 | Claiming full M1 acceptance and product reliance on oracle-checked exactness. Complete all mixed/real/oracle lanes plus integration proofs. Existing Phase 1 legacy route remediation remains a separate production exposure blocker. |
| M2 or subsequent | Guard generation/matching, atomic evidence installation, stale-hit checks, materialization and A4. Adaptive retrieval and agents remain later. |

Preparatory research can specify A4 cost-accounting protocols, fixture trace design, hypothesis and metric manifests, and offline label rubrics for future adaptive retrieval, such as evidence recall, abstention, latency and policy-aware scope checks. These artifacts may use the frozen fresh contracts and public or authorized synthetic corpus data. Algorithm implementation, production configuration changes, retriever routing and cache behavior wait for their respective approvals. [Budget and atomicity proposals](m1-5-transaction-and-policy.md)
