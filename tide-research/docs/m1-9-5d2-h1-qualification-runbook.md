# EKOS M1.9.5D.2 — H1 Cross-Account Qualification Runbook and Provisioning Plan

**Status: NO-GO — not executed.** Production identity provisioning was **not** performed in
this session. §1 below records the determination and the evidence behind it; §2–§6 are the
reproducible procedure, ready to run once the prerequisites in §1 are met.

> Abhi conditionally approved production identity provisioning **in an isolated Windows test
> environment, subject to explicit machine-owner approval**. Both conditions were checked
> before any action was taken. Neither is currently satisfied.

---

## 1. Go / No-Go determination (performed 2026-12-29, read-only)

| Prerequisite | Required | Observed | Met? |
| --- | --- | --- | --- |
| Explicit machine-owner approval for account creation, privilege grants and service registration | Yes, explicit | **No such approval recorded in this session.** Abhi's authorization is conditional *on* it and does not substitute for it | **NO** |
| Isolated Windows test environment | Dedicated/disposable host or VM | This is the engineer's primary daily-driver workstation (`C:\Users\alena\...`, personal profile), not an isolated test host | **NO** |
| Windows edition supporting the standard provisioning tooling | Pro/Enterprise for `secpol.msc`, Local Users and Groups | **Windows 11 Home** — `secpol.msc` and `lusrmgr.msc` are absent; privilege grants would require direct `LsaAddAccountRights` calls or `ntrights.exe` | **NO** |
| Domain membership (for the gMSA option) | Optional | `PartOfDomain = False`, `DomainRole = 0` — standalone. Confirms M-G.1 blocker **B-SEC**: a gMSA is impossible here, so the LSA-secret path is the only option | n/a (expected) |
| `NT SERVICE\EkosOcrBroker` resolves | Required for the broker SID | Does **not** resolve (`LookupAccountNameW` → Win32Error) — expected before service registration | NO |
| `EkosOcrWorker` resolves | Required for the worker SID | Does **not** resolve | NO |

**Verbatim probe output** (`python -m tide.document_pilot.ocr_worker.acceptance_evidence`):

```
OS            : Windows-11  (Microsoft Windows 11 Home)
PartOfDomain  : False
Collector SID : S-1-5-21-<redacted-machine>-1001
  NT SERVICE\EkosOcrBroker         resolves=False
  EkosOcrWorker                    resolves=False
```

### Verdict

**Production isolation remains NO-GO. Nothing was provisioned.** Specifically: no account was
created, no privilege granted, no LSA secret written, no service registered, no ACL or
security policy changed. The existing Windows security configuration of this machine is
untouched.

Three independent blockers would each be sufficient on their own. The decisive one is the
first: **the machine owner has not explicitly approved these operations.** Running them on a
primary workstation on the strength of a conditional authorization would be exactly the
substitution of assumed consent for real consent that the condition exists to prevent.

The Windows 11 Home finding is worth flagging separately to Abhi, because it means H1 cannot
be executed on this host even *with* approval using the standard tooling — a Pro/Enterprise VM
or a dedicated test host is required. That is an environment-provisioning dependency nobody
has costed yet.

---

## 2. Proposed provisioning plan (**PROPOSED — REQUIRES ABHI APPROVAL AND MACHINE-OWNER APPROVAL**)

Least-privilege, reversible, and confined to a disposable host.

### 2.1 Target environment

A dedicated Windows 11 **Pro** (or Enterprise) VM, snapshot taken before step 1, discarded
after qualification. Not domain-joined, matching the production standalone assumption.

### 2.2 Principals

| Principal | Identity | Privileges | Notes |
| --- | --- | --- | --- |
| **A** parent | The interactive test user | none added | The TIDE application's identity |
| **B** broker | `NT SERVICE\EkosOcrBroker` (virtual service account, created by `sc create`) | `SeAssignPrimaryTokenPrivilege`, `SeIncreaseQuotaPrivilege` | Granted via `LsaAddAccountRights`. Fall back to LocalSystem **only** with the trade-off documented |
| **W** worker | `EkosOcrWorker`, local, non-admin | none; **"Deny log on locally"**, "Deny log on through Remote Desktop" | Must **not** be in Administrators — group expansion would make the model-ACL audit unqualifiable (see §4) |
| **X** unauthorized | `EkosOcrProbe`, local, non-admin | none | Exists only to be *refused* on the pipes (§8 items 3–5) |

### 2.3 Steps (each reversible; the rollback column is mandatory)

| # | Action | Rollback |
| --- | --- | --- |
| 1 | VM snapshot | restore snapshot |
| 2 | Create `EkosOcrWorker` with a machine-generated random password (≥ 32 chars, never typed, never logged, never passed on a command line) | `net user EkosOcrWorker /delete` |
| 3 | Create `EkosOcrProbe` likewise | `net user EkosOcrProbe /delete` |
| 4 | Deny interactive/RDP logon for both | remove the deny rights |
| 5 | Store the worker password as an LSA secret owned by the broker service | delete the LSA secret |
| 6 | `sc create` the broker service using **the builder already in the code** (`service_host.scm_create_command`) | `sc delete EkosOcrBroker` |
| 7 | Grant B the two launch privileges via `LsaAddAccountRights` | `LsaRemoveAccountRights` |
| 8 | Create the model source tree; apply the §6 source ACL (worker read+execute, no non-admin write, protected DACL) | delete the tree |
| 9 | Record the three live SIDs | n/a (read-only) |

**Never:** reuse a human's account for W; put the password in argv, an environment variable,
an IPC payload, a log or an exception; grant W any privilege; leave the service registered or
the accounts present after qualification; change machine-wide policy beyond the deny-logon
rights in step 4.

---

## 3. Qualification procedure (run as the parent identity, A)

```powershell
# 0. Confirm the three principals resolve and are distinct.
python -m tide.document_pilot.ocr_worker.acceptance_evidence

# 1. Start the broker service (it owns worker lifecycle; never launch a worker by hand).
sc start EkosOcrBroker

# 2. Collect the full evidence bundle, as the parent, against the live deployment.
python -m tide.document_pilot.ocr_worker.acceptance_evidence --json > evidence-h1.json
```

The collector probes the principals, runs the complete M-G.1 §8 matrix through
`qualify_cross_account`, and writes a bundle with the live SIDs, every check's status and the
requirement traceability table. It **cannot** return a passing verdict on synthesised
identities: `is_cross_account_qualified()` requires every identity-dependent check to be
present and PASS, with no FAIL anywhere.

### Per-item expected outcomes

| §8 item | Expected | How it is observed |
| --- | --- | --- |
| E1 distinct identities | `PASS` with three **live** token SIDs, pairwise distinct | `observed_parent_sid`, `observed_broker_sid`, `observed_worker_sid` all populated |
| E2 authorized round trip | `PASS` | A completes a synthetic OCR session end to end |
| E3 control pipe refuses X | `PASS` | As `EkosOcrProbe`, connecting to `\\.\pipe\ekos-ocr-control` fails; DACL **and** peer-SID both reject |
| E4 data pipe refuses X | `PASS` | Same against the worker's data pipe |
| E5 peer source | `PASS` | The rejection is driven by the peer **process-token** SID, not a payload field |
| E6 worker cannot reach parent | `PASS` | As W, opening an A-owned file and the A↔broker pipe is denied; inherited handles are exactly three |
| **E7 parent cannot terminate W** | **`PASS` — `OpenProcess(PROCESS_TERMINATE, worker_pid)` returns ERROR_ACCESS_DENIED (5)** | The single most important row. It is currently **disproven** same-account |
| E8 broker can terminate W | `PASS` | Broker `TerminateJobObject` kills W |
| E9 no orphans | `PASS` | Kill the broker → W dies bounded; **`sc stop` then `sc start` → zero orphan workers** |
| E10 model policy | `PASS` | Audited against the **real non-admin worker SID** |

**Only if every row is PASS** may `security_claims` levels be raised, and only through
`assert_no_claim_exceeds_evidence(distinct_account_qualified=True)`.

---

## 4. The admin-account trap (empirically verified — do not skip)

`GetEffectiveRightsFromAclW` **expands group membership**. A directory whose only ACE for a
user grants `FILE_GENERIC_READ|FILE_GENERIC_EXECUTE` reports `FILE_ALL_ACCESS` (`0x001f01ff`)
for that user if the DACL also grants Administrators full control and the user is an admin.

**Consequence:** the "worker may not write" half of the model-source policy **cannot be
qualified using an administrator account** as the worker stand-in. E10 requires the real,
non-admin `EkosOcrWorker`. The current test suite uses `NT AUTHORITY\NETWORK SERVICE`
(`S-1-5-20`) as a genuine non-admin stand-in, which is sound for the mechanism but is not the
production principal.

## 5. What this runbook cannot do

- It cannot make a same-account run count. The service host enforces A ≠ B ≠ W, so a
  full-stack end-to-end run through the production control plane is impossible single-account
  **by design** — asserted by
  `test_document_pilot_ocr_integration.py::test_service_host_refuses_dev_same_account_identity`.
- It cannot substitute for real OCR (H4) or an approved model fingerprint (H3). Both remain
  separately gated and `APPROVED_MODELS` stays empty.
- It cannot produce an independent sign-off. That is H7, and the M-G audit was self-performed.

## 6. Rollback (run even if qualification fails)

Restore the VM snapshot. If a snapshot is unavailable, reverse steps 9→2 in order: delete the
service, remove the granted privileges, delete the LSA secret, delete both accounts, delete
the model tree. Then re-run the probe and confirm neither principal resolves.
