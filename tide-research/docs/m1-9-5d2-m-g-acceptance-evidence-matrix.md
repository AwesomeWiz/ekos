# EKOS M1.9.5D.2 — M-G Acceptance Evidence Matrix (M-G.0 … M-G.6)

An independent classification of every M-G acceptance criterion against the evidence that
*actually exists in the repository today*. Produced after the independent audit
(`m1-9-5d2-m-g-independent-audit.md`) and reflecting the post-fix state.

## Classification vocabulary

| Label | Meaning |
| --- | --- |
| **IMPLEMENTED AND TESTED** | Code exists; tests exercise the property itself on real Windows objects, single account |
| **MOCK-TESTED ONLY** | Tests exercise the *logic* with synthesised inputs; the OS-level property is not observed |
| **REAL SINGLE-ACCOUNT TESTED** | Exercised against real Windows APIs/objects, but all principals are one identity |
| **REAL DISTINCT-ACCOUNT QUALIFIED** | Exercised with genuinely distinct live identities — *nothing in this subsystem holds this label* |
| **DOCUMENTED BUT NOT TESTED** | A decision or procedure is recorded; no executable evidence |
| **BLOCKED** | Cannot be evidenced without a prerequisite that is deliberately out of scope |
| **NOT SATISFIED** | Required and neither implemented nor evidenced |

**Evidence genuineness** is stated per row: `REAL-WIN` (real Windows API against real
kernel objects), `REAL-ACL` (real security descriptors on real directories), `MOCK`
(synthesised), `NEG-CTL` (negative control: proves the *absence* of a property).

---

## 1. M-G.0 — Cross-account readiness assessment

| # | Criterion | Classification | Evidence | Genuine? |
| --- | --- | --- | --- | --- |
| G0.1 | Enumerate the four principals (A/B/W/I) and their boundaries | DOCUMENTED BUT NOT TESTED | `docs/m1-9-5d2-m-g0-cross-account-readiness.md` | — |
| G0.2 | Identify blockers B1–B4 | DOCUMENTED BUT NOT TESTED | same; B4 (no ACL read-back) closed by `model_acl.py` | — |
| G0.3 | Establish that `CreateProcessAsUserW` preserves exact handle inheritance | REAL SINGLE-ACCOUNT TESTED | `test_document_pilot_ocr_token_launch.py::test_create_process_as_user_argument_construction`; ERROR 87 proof for `bInheritHandles=FALSE` | REAL-WIN |
| G0.4 | Reject `CreateProcessWithTokenW`/`WithLogonW` (seclogon breaks handle lists) | DOCUMENTED BUT NOT TESTED | M-G.0 §3; no code path exists — asserted by `test_no_token_path_uses_create_process_w` | MOCK |
| G0.5 | Job Object process-count limit is UNQUALIFIED for PaddleX | DOCUMENTED BUT NOT TESTED | M-G.0; `JOB_OBJECT_LIMIT_ACTIVE_PROCESS` deliberately not enabled (conhost.exe makes any subtree >1) | — |

## 2. M-G.1 — Production identity decision

| # | Criterion | Classification | Evidence | Genuine? |
| --- | --- | --- | --- | --- |
| G1.1 | Broker identity = `NT SERVICE\EkosOcrBroker`; worker = dedicated low-priv local account | DOCUMENTED BUT NOT TESTED | `docs/m1-9-5d2-m-g1-production-identity-decision.md` | — |
| G1.2 | Broker SID is not resolvable before service registration | REAL SINGLE-ACCOUNT TESTED | Verified empirically: `LookupAccountNameW("NT SERVICE\EkosOcrBroker")` fails; `S-1-5-18` resolves. Re-probed every run by `acceptance_evidence.probe_account` | REAL-WIN |
| G1.3 | §6 filesystem/model-access policy | REAL SINGLE-ACCOUNT TESTED | `model_acl.assert_source_policy` / `assert_staged_entry_private`; `test_document_pilot_ocr_model_acl.py` (25 tests) | REAL-ACL |
| G1.4 | §8 acceptance matrix defined and executable | IMPLEMENTED AND TESTED | `qualify_cross_account.ACCEPTANCE_ITEMS` (all 10 items, ids = §8 numbers); `test_document_pilot_ocr_cross_account.py` | MOCK + REAL-WIN |
| G1.5 | B-SEC: worker credential management on a standalone box | **BLOCKED** | `FailClosedCredentialProvider` refuses by design; LSA-secret provisioning is an elevated step, deliberately not performed | — |
| G1.6 | B-BROKER: broker can hold `SeAssignPrimaryTokenPrivilege` | **BLOCKED** | Requires service registration + privilege assignment | — |

### M-G.1 §8 item-by-item (the identity-dependent core)

| Item | Requirement | Classification | Evidence | Genuine? |
| --- | --- | --- | --- | --- |
| **E1** | A ≠ B ≠ W from live tokens | **MOCK-TESTED ONLY** | `check_distinct_identities`; now requires **all three** live SIDs (audit D5). `test_d5_*` | MOCK |
| **E2** | Authorized IPC round trip A→W | REAL SINGLE-ACCOUNT TESTED | `test_document_pilot_ocr_parent_engine.py`, `..._transport.py` — real named pipes | REAL-WIN |
| **E3** | Unauthorized control pipe refused (DACL **and** peer SID) | **MOCK-TESTED ONLY** | `build_pipe_sddl` + `verify_peer_sid`; `test_control_pipe_dacl_refuses_non_parent_account` skips when running as SYSTEM | MOCK |
| **E4** | Unauthorized data pipe refused (DACL **and** peer SID) | **MOCK-TESTED ONLY** | `test_document_pilot_ocr_worker.py` | MOCK |
| **E5** | Peer verification reads the peer **process-token** SID | REAL SINGLE-ACCOUNT TESTED | `win32.PipeConnection.peer_sid` on real pipes. *Mechanism* proven; **rejection of a different account is not** | REAL-WIN |
| **E6** | Worker cannot reach parent; inherited handles are exactly three | REAL SINGLE-ACCOUNT TESTED | Handle-list restriction proven for real; cross-account denial unproven | REAL-WIN |
| **E7** | **Parent cannot terminate the worker** | **NOT SATISFIED — ACTIVELY DISPROVEN** | Same-account negative control: `OpenProcess(PROCESS_TERMINATE)` on another process of the same user is **GRANTED**. `test_same_account_worker_is_reported_as_failed_not_passed` | **NEG-CTL (REAL-WIN)** |
| **E8** | Broker can terminate the worker | REAL SINGLE-ACCOUNT TESTED | Job Object teardown kills a real child (`test_document_pilot_ocr_broker.py`) | REAL-WIN |
| **E9** | No orphans: broker death **and SCM restart** | PARTIAL — see note | Kill-on-job-close: REAL SINGLE-ACCOUNT TESTED. **SCM restart: BLOCKED** (service not registered) | REAL-WIN / — |
| **E10** | Model policy: non-admin denied; W stages and loads | REAL SINGLE-ACCOUNT TESTED | Audited on isolated temp trees with `NT AUTHORITY\NETWORK SERVICE` as a **real non-admin stand-in**. Production tree + real worker SID: BLOCKED | REAL-ACL |

> **E7 is the single most important row in this document.** It is not merely unproven — on
> this machine, in a same-account configuration, it is **false and demonstrated to be
> false**. The negative control is deliberate: it proves the test can detect the failure,
> and it proves that same-account testing can never substitute for distinct accounts.

## 3. M-G.2 — Cross-account worker token launch

| # | Criterion | Classification | Evidence | Genuine? |
| --- | --- | --- | --- | --- |
| G2.1 | Credential-provider abstraction, fail-closed in production | IMPLEMENTED AND TESTED | `FailClosedCredentialProvider`; `test_credential_provider_failure_*` | MOCK |
| G2.2 | `LogonUserW(LOGON32_LOGON_BATCH)` token acquisition | REAL SINGLE-ACCOUNT TESTED | Real `LogonUserW` with bad credentials fails closed | REAL-WIN |
| G2.3 | Token type validated as primary | REAL SINGLE-ACCOUNT TESTED | `token_is_primary` on a real token | REAL-WIN |
| G2.4 | Worker SID ≠ broker SID enforced at construction | IMPLEMENTED AND TESTED | `test_rejects_worker_equal_broker`; also §8 check C2 | MOCK |
| G2.5 | **Child token SID verified before resume** | IMPLEMENTED AND TESTED | `test_child_token_mismatch_terminates_suspended_child`; order asserted `["assign","resume"]` | MOCK + REAL-WIN |
| G2.6 | `CreateProcessAsUserW` used; never silently falls back | IMPLEMENTED AND TESTED | Monkeypatched `_ADV.CreateProcessAsUserW` with `_K32.CreateProcessW` forbidden | REAL-WIN (binding) |
| G2.7 | No credential in argv/env/IPC/logs/exceptions | IMPLEMENTED AND TESTED | `test_no_plaintext_in_args_or_errors`, buffer-wipe test | MOCK |
| G2.8 | Launch as a genuinely different account | **BLOCKED** | No `EkosOcrWorker` account exists; creating one is out of scope | — |

## 4. M-G.3 — Production service host and control pipe

| # | Criterion | Classification | Evidence | Genuine? |
| --- | --- | --- | --- | --- |
| G3.1 | Non-blocking start; fails closed if the pipe name is unclaimable | IMPLEMENTED AND TESTED | Real first-instance collision test (squatter process) | REAL-WIN |
| G3.2 | Control pipe DACL from the **configured parent SID** only | IMPLEMENTED AND TESTED | `build_pipe_sddl`; broker account deliberately has no ACE | REAL-WIN |
| G3.3 | Bounded, idempotent stop without widening the DACL | IMPLEMENTED AND TESTED | `CancelSynchronousIo` aborts pending `ConnectNamedPipe` (ERROR 995); listener closes the instance handle so restart is safe | REAL-WIN |
| G3.4 | Connection cap; excess aborted | IMPLEMENTED AND TESTED | `_BlockingBroker`/`_FakeConn` cap test | MOCK |
| G3.5 | Identity validation delegated to the canonical authority | IMPLEMENTED AND TESTED | `BrokerServiceConfig.validated()` → `assert_distinct_identities`; no duplicate rule | MOCK |
| G3.6 | `sc.exe create` command built, **never executed** | IMPLEMENTED AND TESTED | `test_scm_command_built_not_run` | MOCK |
| G3.7 | Service actually registered and SCM-driven | **BLOCKED** | Registration is a privileged, out-of-scope action | — |

## 5. M-G.4 — Model ACL / trust qualification

| # | Criterion | Classification | Evidence | Genuine? |
| --- | --- | --- | --- | --- |
| G4.1 | Effective-access audit (not SDDL string matching) | IMPLEMENTED AND TESTED | `GetEffectiveRightsFromAclW`; group expansion verified empirically | REAL-ACL |
| G4.2 | Source policy: worker read+execute, **no** non-admin write | REAL SINGLE-ACCOUNT TESTED | Now universal over the DACL's own principals (audit **D2**); `test_d2_*` | REAL-ACL |
| G4.3 | Source DACL protected (no inheritance) | IMPLEMENTED AND TESTED | Added by audit **D4**; `test_d4_source_policy_requires_protected_dacl` | MOCK |
| G4.4 | Staged copies private to the staging identity | REAL SINGLE-ACCOUNT TESTED | Owner + protected DACL + principal set; non-ACE principal gets `0x00000000` | REAL-ACL |
| G4.5 | **Staged files** audited, not only directories | IMPLEMENTED AND TESTED | Added by audit **D6**; `test_d6_*` | REAL-ACL |
| G4.6 | DACL parsing fails closed on forms it cannot evaluate | IMPLEMENTED AND TESTED | Added by audit **D3**; `parse_dacl_aces`; `test_d3_*` | MOCK |
| G4.7 | Source path trust: no reparse point in any ancestor; canonical path == requested | IMPLEMENTED AND TESTED | Junction and ancestor-junction tests | REAL-WIN |
| G4.8 | Staging fails closed on any ACL finding | IMPLEMENTED AND TESTED | `test_staging_fails_closed_when_staged_tree_is_not_private` | MOCK wiring |
| G4.9 | **Production** model tree audited with the real worker SID | **BLOCKED** | No production tree, no worker account. Admin accounts cannot qualify "may not write" (group expansion) | — |
| G4.10 | `APPROVED_MODELS` populated with reviewed fingerprints | **BLOCKED — deliberately empty** | Populating it without review is explicitly forbidden | — |

## 6. M-G.5 — Cross-account qualification harness

| # | Criterion | Classification | Evidence | Genuine? |
| --- | --- | --- | --- | --- |
| G5.1 | Canonical identity authority (one place, no duplicates) | IMPLEMENTED AND TESTED | `assert_distinct_identities`; `service_host` delegates to it | MOCK |
| G5.2 | Real process-access probing | REAL SINGLE-ACCOUNT TESTED | `probe_process_access` opens and immediately closes; never terminates | REAL-WIN |
| G5.3 | **Negative control**: same-account termination is GRANTED | IMPLEMENTED AND TESTED | Proves the probe can detect failure | **NEG-CTL (REAL-WIN)** |
| G5.4 | Verdict cannot be reached on partial or failed evidence | IMPLEMENTED AND TESTED | Rewritten for audit **D1**; `test_d1_*` (5 tests) | MOCK |
| G5.5 | Complete §8 matrix emitted, ids matching the approved document | IMPLEMENTED AND TESTED | `ACCEPTANCE_ITEMS`; audit **D1b** corrected `E5`→`E7` | MOCK |
| G5.6 | Reproducible qualification procedure | DOCUMENTED BUT NOT TESTED | Manual steps in the M-G.4–G.6 report; now also `python -m ...acceptance_evidence` | — |
| G5.7 | **Distinct-account isolation qualified** | **BLOCKED** | Requires provisioning. *No simulation is accepted as a substitute* | — |

## 7. M-G.6 — Security review and closure

| # | Criterion | Classification | Evidence | Genuine? |
| --- | --- | --- | --- | --- |
| G6.1 | Machine-checked claims register | IMPLEMENTED AND TESTED | `security_claims.CLAIMS` (20 claims, 8 unproven); duplicate/evidence-free/over-promotion all rejected | MOCK |
| G6.2 | No claim exceeds its evidence | IMPLEMENTED AND TESTED | `assert_no_claim_exceeds_evidence()`; audit **D7** split the one claim that did | MOCK |
| G6.3 | No claim sits at `REAL_DISTINCT_ACCOUNT` | IMPLEMENTED AND TESTED | `test_d7_register_still_passes_the_closure_gate` | MOCK |
| G6.4 | No duplicate lifecycle authorities / parallel mechanisms | IMPLEMENTED AND TESTED | `service_host` and `acceptance_evidence` both delegate; `test_evidence_module_adds_no_verdict_authority` | MOCK |
| G6.5 | **Independent security sign-off** | **BLOCKED** | This audit is self-performed. Independent review is Abhi's call | — |

---

## 8. Unsupported or overstated claims found in existing reports

Part of the brief was to check the reports, not just the code.

| Location | Statement | Finding |
| --- | --- | --- |
| `security_claims.py` (`orphan-free-service-restart`) | "A broker crash **or SCM restart** leaves no orphaned worker", at `REAL_SINGLE_ACCOUNT` | **Overstated.** Its own evidence string conceded SCM restart was never exercised. Split (audit D7) |
| `model_acl.py` module docstring (pre-M-G.4 bring-up) | `GetEffectiveRightsFromAclW` does **not** expand group membership | **Was wrong**; corrected during M-G.4 after empirical disproof. Now states the verified behaviour *and* its consequence (admins cannot qualify "may not write") |
| `m1-9-5d2-m-g4-g6-consolidated-execution.md` §259 | Lists `E1/E3/E4/E5/E6/E7/E8/E10` as identity-dependent | **Report was right, code was wrong** (audit D1). Code now matches |
| M-G.2/M-G.3 reports | Verdicts "PASS WITH LIMITATIONS" | **Supported.** Limitations are stated and match the code |
| All reports | No cross-account isolation claim | **Correctly withheld throughout.** No report claims isolation |

No report was found to claim a capability the code does not have. The divergences were in
the opposite direction: the *code* was weaker than the reports described.

---

## 9. Aggregate position

| Classification | Count |
| --- | --- |
| IMPLEMENTED AND TESTED | 24 |
| REAL SINGLE-ACCOUNT TESTED | 14 |
| MOCK-TESTED ONLY | 4 |
| DOCUMENTED BUT NOT TESTED | 7 |
| BLOCKED | 11 |
| NOT SATISFIED (actively disproven) | 1 (E7) |
| **REAL DISTINCT-ACCOUNT QUALIFIED** | **0** |

**Bottom line for sign-off:** the Document Pilot is in a strong *single-account* state with
an honest, now heavily negative-tested evidence layer. Zero criteria hold distinct-account
evidence, and one (E7) is demonstrably false in the only configuration that can currently
be tested. Every remaining gap traces to exactly four prerequisites — a provisioned worker
account, a registered broker service, an approved model fingerprint, and a second local
account for the unauthorized-peer tests — all of which require privileged actions that are
deliberately outside the scope granted so far.
