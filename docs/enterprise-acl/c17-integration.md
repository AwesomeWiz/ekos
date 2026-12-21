# C-17 integration for Abhishikth and Arnold

This branch carries Abhishikth’s controlled scheduler adapter from `e491d9851e76bbeebb71cf2b910f063789f9d96a` and Arnold’s release implementation from `d04d7e877dc3354a6d8da2bc3d94cd3ac21c90dc`. Both 0006 migrations and 0007 must be present. Use one local SQLite ledger with its writer protocol and trusted clock.

| Entry point | Inputs, output and ordering |
|---|---|
| `FreshQueryService(store, fixture).prepare(db, credentials, request)` | Internal development-mode admission. Resolves a persisted active user and connector-read permission. Passes a fixed historical bound query, snapshot point, mapping, trusted source catalog and deadline to the scheduler. Returns a private status and release receipt. |
| `run_fresh(store, recipient, request, catalog, *, admitted)` | Acquires certified scope and version coverage, evaluates B0, checks complete native witnesses and seals immutable public bytes. Only exact and exact-empty can have releasable payloads. |
| `ReleaseStore.seal(fence, authority, request_digest, response, *, ttl_seconds, authority_check, evidence_key=None, binding=None)` | The private A3 binding includes request identity, policy digest, scopes, resources, generation, native proof, deadline and optional latest head. The writer verifies the full fence, policy lineage, versioned ACL head, payload digest binding and current eligibility. |
| `FreshQueryService.claim(db, credentials, release_id)` / `claim_fresh(store, recipient, release_id, *, admitted)` | Reauthenticate the recipient. `authorized_claim(store, release_id, recipient)` calls `store.claim(release_id, recipient=recipient, authority_check=lambda: True)`. For a bound release the store independently rebuilds and checks the durable authority and payload inside its writer transaction. |
| `FreshQueryService.acknowledge(db, credentials, delivery)` / `acknowledge(store, recipient, delivery)` | After the authenticated receiver acknowledges the exact bytes, complete with the original claim token. This clears the pending payload and binding. A different claimant cannot complete it. |

The suggested `lambda: session.pin.fence(task)` is not the release adapter here. The scheduler runs its admission/fence checks outside the release transaction. The seal callback checks only the deadline. Keep callback execution local and read-only. Calling `session.seal()`, opening another writer or calling a provider from the callback can deadlock or make lock duration depend on network service.

**Executable example.** Run the application fixture in a disposable backend checkout with SQLite and the repository research package available. The test creates a signed test identity, restores a versioned temporal fact, publishes a certified scope, calls prepare, rejects a foreign claim, claims and acknowledges the immutable bytes, then withdraws the ACL before a second claim. It also checks development admission and the public route list.

```sh
cd backend
POSTGRES_URL=sqlite:///./test.sqlite ../.venv/bin/python -m pytest -q tests/test_durable_fresh_service.py
```

For a caller that already holds the authenticated credentials, fixture and transport, the handoff is:

```python
def deliver(service, db, credentials, request, send_and_wait_for_ack):
    pending = service.prepare(db, credentials, request)
    if pending.release_id is None:
        return False
    delivery = service.claim(db, credentials, pending.release_id)
    if delivery is None:
        return False
    if send_and_wait_for_ack(delivery.recipient, delivery.claim.release_id, delivery.payload):
        service.acknowledge(db, credentials, delivery)
        return True
    return False
```

**Crash and concurrency.** One committed claim owns a release across processes sharing the SQLite file. A crash before sealing commit leaves no release. A sealed release can be claimed by the authenticated recipient. Once claimed, a timeout or missing acknowledgement leaves ambiguous delivery. After establishing abandonment, use `recover(send, *, authority_check_for, redeliver=False, min_claim_age_seconds=...)` to void it and evaluate again. The default zero age is appropriate only after quiescence. Generic recovery cannot send a recipient-bound sealed response. Revocation after a claim cannot recall bytes. Physical delivery may occur zero or more times across evaluations.

**Deployment limit.** Admission in the application database and claim in the research ledger are distinct transactions. Production needs a trusted bridge for user/connector withdrawal and a bound authenticated receiver. Multi-host writers, storage replication, model input, live ACL publication, range streaming and HTTP serving have no joint deployment certification.

## Compatibility with Arnold’s December 22 branch review

At `551eeb38844446c53b4a90ba52b356f5d42e0a09`, Arnold adds source-observation migration 0008, temporal ingestion and A2 lifecycle checks. His delta from `fb2bc0a` leaves release.py untouched. Migration 0008 belongs to his ingestion path. Entry points on Antony’s branch retain the signatures above.

For Abhishikth’s pinned scheduler, the prepare/evaluate/seal functions are internal integration points. Their contract is one pinned read, the original native evaluation result and a fresh writer check before sealing. For authenticated dispatch, the authoritative check is the bound reacquisition inside claim. For LATEST, Eligibility requires the requested known epoch to equal the snapshot’s committed head, and the writer compares that same head again at seal and claim. Arnold’s request to rotate lineage atomically on publisher replacement remains a shared N-1 decision. Until ratification, explicitly rotate and recertify before replacing the publisher. [Arnold’s coordination items](https://github.com/AwesomeWiz/ekos/blob/551eeb38844446c53b4a90ba52b356f5d42e0a09/tide-research/docs/c17-integration-guide-arnold.md)
