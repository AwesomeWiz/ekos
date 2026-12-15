# Shared contract closure candidate 1 · 15 December 2026

Working tree on phase-2-integration at 1746c7671b89eb76d5f8f40161e32d471f50fb2b. No new commit or publication. The [integration report](phase2-team-integration.md) remains the baseline. This addendum supersedes its contributor availability, security, integrity and acceptance findings.

| Input | Review and disposition |
|---|---|
| Arnold 9d3e921956c4cf7e312c023a16b69b6b0367eb8e | Already integrated. No newer published 6,400-state experiment found. Reported 6,260 agreements and 140 P-14 splits are external evidence only. |
| Antony 43fe7989903e683e4401dfade336d210fba3b46d through edc2fca2b57f89f1fede0f3a510061a21dcdd5a1 | Integrated permission publication, authentication, demo gate, configured URL binding, local Docker bindings, frontend corrections, seven byte recoveries and documentation. Omitted the contributor-specific CI workflow. Added production POST checks. |
| Alen 74378ffb45f91ba9e4a52a88b96526e906f4d46f | Published D4.3. Integrated oracle subtree unchanged, including policy and transition tests. No production compiler or media provider present. |
| Abhishikth bedaa516ccafba82da81fdf4261acfa72d186566 and main 8bf84f9d887808e2a3824e33fcc71ffb70ecd69b | Historical R8 and Phase 1 inputs unchanged. Evaluator, labels and 94 original cases retained. |

## Decision packet for Abhishikth, Arnold, Antony and Alen

Please record approve or amend against P-14/1, P-17/1, registry v1, C-08 v2, C-09 and C-17 below. For amendments identify the specific row and one distinguishing case. Confirm the proposed A1 output boundary and joint replay criteria with that response. Existing M1 research decisions remain in force. Abhishikth proposes A, Antony supports it conditionally, Arnold requests explicit cardinality, and Alen has preserved both alternatives. No unanimous decision is recorded on any of these revisions. Source owners must separately certify native mappings.

### P-14/1 · proposed normative text

For List and Count v1 at a fixed tenant, source instance, valid instant and known epoch, membership is a positive relation. An eligible authorized EFFECTIVE assertion for P satisfying the other predicates supports membership in P. An EFFECTIVE assertion in Q does not independently negate that support. There is no query-level functional dependency from issue to one project across separate assertions. A relevant visible OBSERVED assertion retains the existing uncertainty rule. A hidden assertion contributes neither support nor contradiction. Retain source inconsistencies for separately authorized diagnostics.

Basis is TIDE v1 scope, §§6.1–6.2 and the master v2 positive conjunctive restriction. Neither specifies native exclusivity for this predicate. Simultaneous distinct assertions may be mirrors. Never merge source instances by display name. True duplicate versions collapse, separate proofs survive. An illegal overlap of versions of one fact is an integrity problem. A missed move requires decertification and reconciliation across affected VT partitions. The query rule cannot repair lost history.

In the same project a qualifying assertion and a visible contradictory excluded status or priority currently produce insufficient_data. An unknown required predicate can also cause insufficiency. The specification lists CONFLICT separately. Reserve a distinct reviewed conflict projection for established visible contradictions, including cross-project contradictions if exclusivity is later adopted. Do not recode ignorance, integrity errors or denied evidence as conflict. Keep both P-14 regressions until a new version is independently judged. D4.3 still provisionally groups the Q assertion, producing insufficient_data where B0 returns the P member.

### P-17/1 · partial ordering for review

The [oracle definition](../../tide-oracle/tide_oracle/evaluate.py) ranks unavailable above insufficient_data above exact. B0 checks in implementation order. Proposed gates below govern release. They leave ordering within a gate and the public conflict encoding open.

| Gate | Internal treatment | Evidence or outstanding decision |
|---|---|---|
| Binding and trusted identity | Refuse malformed, unsupported or untrusted context before reading. Reject tenant mismatch. | Never accept a caller-supplied role or policy epoch as authority. |
| Authority and snapshot | Outage, indeterminate relevant ACL, expired authority, stale epoch, lineage mismatch or invalid snapshot prevent release. Reacquire or withhold. | D4 pin mismatch is an input refusal without semantic judgment. A local pin lacks independent authority lineage. |
| Certified universe | Missing data coverage or absent mapping gives insufficient_data. Wrong mapping identity invalidates the read. | Future epoch plus incomplete certificate and wrong mapping scope plus incomplete certificate both give B0 insufficient_data versus oracle unavailable on deliberately combined inputs. Prefer invalid-read precedence subject to approval. The live SQLite reader already rejects future epochs. |
| Authorized semantics | Explicit denial and absent grants under certified policy exclude support before joins, grouping, conflict and count. Unknown coverage never acts as an empty grant set. | Hidden conflicts have no effect. Missing required evidence can cause insufficiency. Certified absence can be exact empty. Distinguish visible conflict as above. |
| Construction and dispatch | Emit only complete exact support at a valid seal. Refuse truncation or stale bytes. | Generic withholding for sensitive failures. No internal traces, hidden IDs, counts or cache flags. |

The separate resolver regression in test_resolvers.py also documents unresolved author plus inconsistent author versions. Evaluate relevant authorized integrity failures only. Do not scan hidden rows to choose a more specific failure.

### Registry v1 and C-09

Adopt the [four existing registry rows and responsibility matrix](team-contracts-v1.md#registry) with these certification conditions. Each certificate binds source instance, tenant, template/version, partition and join frontier, VT interval, TT watermark, lifecycle completeness, mapping authority and reconciliation generation. Expired, incomplete or stale certificates cannot prove emptiness. Arnold certifies data and history, Antony current ACL coverage, Abhishikth query semantics, Alen independent expectations. No owner alone certifies the composition.

* service_owners(service_id) requires ownership history, removal and alternative owners. Guard service and all provenance.
* open_high_priority(project_id) and count_open_high_priority(project_id) require a versioned workflow and priority mapping, moves, unscoped candidates, observed uncertainty, closure and reopen history. Count equals distinct List cardinality with identical support.
* issue_resolvers(issue_id) requires episode-bounded issue, resolves, commit_with_author and author coverage. Guard absent join partners too. Preserve all four-atom paths per distinct commit and author.

Keep project_id=P, project_id=<unscoped>, @time_basis=observed and issue.*. Compare old and new images, including deletes and previously absent matches. Under A, an effective row outside P cannot enter the candidate set unless a transition touches a targeted key. That argument requires complete event images and independent policy, mapping, provenance, coverage and time fences. Missing fields require broad invalidation. A source-wide observation guard can overmatch. Keep tenant isolation even for broad invalidation.

The new paired experiment uses Arnold's real maintenance with test-only drafts on an 11-step trace per template. On nine eligible exact predecessors per template, three keys caught eight changes with zero unnecessary invalidations. Four keys caught eight with one unnecessary invalidation. Neither missed a change. Two insufficient states were never installed. The trace covers moves, empty results, mirrors, unscoped facts, basis transitions and deletion. Existing replay covers corrections, mapping checks, permission and coverage changes separately. The three-key optimization remains experimental. Neither this trace nor query comparison establishes general soundness.

### C-08 v2

[Separate v2 corpus](../tests/test_policy_replay_v2.py) uses four neutral seed packets and 12 policy generations each. A Python -I [test transport](../tests/oracle_policy_probe.py) gives Alen's in-process v2 evaluator data with null v1 policy, raw rules, role memberships, scopes, explicit expiry judgment and authority pin. Alen's own builders derive bindings from records. No B0 decisions or labels cross the boundary. Compare native identities, counts, complete witnesses and fact/source versions. Test stale and foreign pins separately.

Direct and role grants, deny precedence, provenance withdrawal, recurrence, exact case-sensitive resource IDs and default denial agree on this controlled subset. Unknown, unavailable and expired single scopes trigger whole-authority withdrawal locally. D4 supports resource-sensitive indeterminacy. A partial outage, multiple overlapping scopes, independent binding certificates and inherited ACLs require further review. Require opaque tenant-qualified IDs, explicit source-version bindings and no case folding. Reject conflicting bindings. Canonicalize duplicate rule tuples before building the test view. The oracle parser rejects duplicates while TenantPolicy uses sets. Specify policy authority lineage separately from data lineage, comparison clock, scope validity and versioned wire envelope. The test uses the ledger lineage as a controlled common identity. The production resolver has no such durable policy identity.

### A1 interface and C-17

TIDE §8.1 and the master assign production A1 to Alen. Implement a separate compile(bound_query, certified_view, policy_pin, native_B0_result, limits) returning a complete draft or typed refusal. Do not import oracle logic. Use the existing EvidenceDraft for storage and agree the following additional metadata before enabling installation.

* Canonical key binds tenant, principal, trusted resource universe, template/version, canonical parameters, VT and TT selectors, source mapping revision and digest, data and authority lineages. Use sorted-key compact UTF-8 JSON with explicit typed identifiers, normalized UTC and no unordered arrays. Include actual point, snapshot ID, generation vector and compiler revision in bundle identity. Digest the complete canonical payload including proof groups, excluding the digest field.
* Preserve every row, exact count, alternative witness and ordered atom role. Register the union of fact/version, provenance/version and required ACL resources, absent-match guards, coverage partitions, mapping and policy dependencies. Include the first time a relevant inclusion or exclusion can change, including previously absent rows. Refuse latest reuse without a proven boundary.
* Bound candidate and join work, witness count, encoded bytes, postings, memory and deadline. Oversized retention bypasses storage. Never truncate a result. Install atomically only against the captured fence. Test duplicate deliveries, proof withdrawal, empty joins, expiry, overflow and concurrent writes against independent D4 judgments.

[C-17](tide-shared-contracts-proposed-v1.md#c-17--resolution-and-authorized-dispatch) is the proposed resolution and authorized dispatch boundary. TIDE §8.3 governs A3. The joint acceptance sequence is independent fresh evaluation, production draft, fenced installation, data or permission transition, dependency assessment, invalidation or reuse, complete reauthorization, serialized release and independent comparison at the actual sealed point. Record hit, fresh fallback, withheld, failed install and mismatch separately.

| Replay stage | Actual evidence | Remaining gate |
|---|---|---|
| Fresh and policy changes | SQLite and pinned native evaluation on every template, 48 policy states plus eight pin refusals. Partial and total revocation, repeats, unknown and outage cases. | Independent production ACL publisher and lineage |
| Cache miss and repeated resolution | Real local resolver called twice per certified state. Compare sealed projection to the independently checked native result. Old pins rejected. | Compact citation bytes lack full proofs. Zero production guarded hits credited |
| Installation and changes | A2 tests cover stale install, competing writes, dirty state, rollback, recurrence, gaps and unrelated updates. Existing AT01 provides insertion, move, correction, alternative and future-boundary controls. | No production A1, durable C-14 key, automated repair or latest expiry proof. No joint production lane passed |
| Release | Session.seal checks data, mapping, coverage, epoch and lineage under SQLite writer exclusion with local policy lock. R8 buffers. | Multi-worker immutable dispatch remains blocked |

Antony's connector fix ties ordered observations to predecessor and lineage. Policy, outbox and cursor share one writer transaction. Async refetch requires a pre-fetch fence and stable event ID. Retries preserve their receipt. Legacy digest cursors need complete republication. The deny-set observer is not a user/role ACL synchronizer. Restore tests reject an old publisher fence even at equal epoch. Require restore to invalidate all previous authorization and cached output before reopening reads.

Arnold and Antony must serialize every relevant writer and final dispatch across workers. Revalidate current generations, coverage, expiry, mapping and every required proof under one durable ordering mechanism. Seal immutable bytes and record their identity and decision point before releasing that protection. Reject or reevaluate on mismatch. On crash discard ambiguous pending deliveries and require a new check before retry. Check separately before model input. No claim of recalling dispatched bytes, timing isolation or safe evidence streaming.

## Remaining work

* Alen owns production A1 and independent judgments on the amended cases. For master M1 deliver a document pilot with immutable tenant/source/revision, extraction version, derivative digest, parent lineage, page, coordinate system, region and evidence text offsets. Test a known document against expected page and region, stale revision rejection and inaccessible parent exclusion. Broader scan, image, diagram, audio and video work remains separate.
* Arnold must certify VT partitions and missed moves, guarantee old/new event completeness and provide durable data fencing. Test restore and delayed reconciliation against historical answers.
* Antony must synchronize live authority and role bindings, implement durable dispatch with Arnold, authorize both parent and derivative, recheck preview access after revocation and deliver authorized citations without leaking locator handles.
* Abhishikth maintains the registry and comparison harness. After approval add versioned labels, replay every template through the actual production compiler and measure repair and retention before seeking A4 authorization.

A4 remains no-go. Preserve the preliminary 100-step results of 252 selective invalidations with zero misses and 210 unnecessary, four record-only invalidations with 38 misses, and 400 relation-wide invalidations with zero misses and 358 unnecessary. Measure repairs per dirty interval, incremental rebuild CPU, rejected probes, fresh fallback, retries and failed installs. Charge actual retained bytes including indexes and transient replacement separately. Match workloads, clocks, ACLs, model, hardware, budgets and required evidence against fresh B0 and other admissible baselines. No A4 code introduced.

## Verification record

[Seven-file digest table and original recovery procedure](../../docs/phase2-integrity.md). Verified each local file byte-for-byte against edc2fca and its pre-existing SHA-256. Compared HEAD LF blobs against the historical Git digests and confirmed identical LF-normalized content. Five result JSON files used CRLF. The BGE and Chroma sources used mixed endings. Git core.autocrlf is true here. The seven narrow -text attributes preserve exact bytes when staged and checked out, with CR interpreted as an end-of-line character for whitespace diagnostics. No result serialization or expected hash was changed. The frozen inventory and archived R3 checks pass.

All 22 D4 changes match the published files after checkout newline normalization. Homebrew's reported sitecustomize loading under -I is consistent with distributor startup interference. This Windows CPython 3.12.14 -I probe had no sitecustomize. No Homebrew rerun or -S workaround. The unchanged isolated-process checks remain mandatory. The reported 64/66 mutation result was not reproduced from a published mutation runner. b1_pin_dropped appears inert given earlier before/after pin checks. policy_set_without_atoms appears equivalent for exact resources already enumerated by scopes and rules. Keep both cases and revisit inherited, wildcard or derived permissions before assuming equivalence.

Commands from the root using the [existing disposable database and Python setup](team-verification.md). The default CI core also discovers the new tests. The combined run started before the added tests were collected. Counts below are separate runs and overlap.

~~~powershell
$py=(Resolve-Path '.runtime/python/*/python.exe').Path
$env:PYTHONPATH=(Resolve-Path '.venv/Lib/site-packages').Path
$env:AEKOS_R4_LIVE='1'
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'
& $py tide-research/verify_team.py --all
& $py -m pytest -q -p no:cacheprovider tide-research/tests/test_closure_controls.py tide-research/tests/test_policy_replay_v2.py tide-research/tests/test_team_integrity.py
~~~

In separate shells used the strict variables from team-verification.md with pytest -q -s -rs -p no:cacheprovider --tb=short over test_at01_integration.py and the three files above. Backend used the same disposable SQLite, random JWT and unique basetemp command as team-verification.md. Frontend used npm.cmd test and npm.cmd run build.

* Five fresh lanes passed 94/94 each. Combined research 604 passed, one Ollama timeout skip. Final focused controls 10 passed. Initial new-test errors were a lineage property called as a function, duplicate generated rules and a tuple supplied instead of a guard factory. Corrected test inputs without changing product behavior.
* Backend 175 passed, one Starlette/httpx deprecation warning. Demo-off production GET and POST routes return 503 with no-store. Frontend 57 passed, two live backend skips, production build passed.
* Formal guarded AT01 and master M1 remain open pending production A1, guarded replay, approved semantics, certified sources and the document pilot. No public Phase 2 endpoint or production streaming enabled.
* Independent oracle 3,241 passed with opt-ins, including unchanged independence checks. No final failures.
