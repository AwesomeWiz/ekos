"""C-17 (proposed): sealed release of exact response bytes, delayed dispatch and crash recovery."""

import hashlib
import json
import sqlite3
import subprocess
import sys
import threading
import time
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from test_maintenance_a2 import P, Q, T, World, draft
from tide.issue_model import CountOpenHighPriorityQuery
from tide.maintenance import Maintenance
from tide.ops import backup, restore
from tide.release import Authority, Claim, ReleaseRefused, ReleaseStore
from tide.store import Ledger

BYTES = b'{"status":"exact","visible_count":1}'
REQUEST = hashlib.sha256(b"count_open_high_priority:jira:demo:project:100").hexdigest()


class Clock:
    def __init__(self):
        self.now = datetime(2026, 6, 1, tzinfo=timezone.utc)

    def __call__(self):
        return self.now


def setup(tmp_path):
    w = World(tmp_path / "l.db")
    w.upsert(draft(1, 1, P))
    clock = Clock()
    return w, ReleaseStore(w.ledger, clock=clock), clock


def authority(fence, generation=1):
    return Authority(T, "synthetic:user:analyst", fence.policy_epoch, generation, ("synthetic:res:issue-1",))


def answer(w):
    """Compute under one fence, like A3 would: the fence comes from the same view as the snapshot."""
    shape, snapshot, fence = w.evaluate(CountOpenHighPriorityQuery(P))
    return fence


def allow():
    return True


def deny():
    return False


class Receiver:
    def __init__(self, fail_times=0):
        self.received, self.fail_times = [], fail_times

    def __call__(self, release_id, payload):
        if self.fail_times:
            self.fail_times -= 1
            raise ConnectionError("client went away")
        self.received.append((release_id, payload))


def test_seal_then_dispatch_sends_exact_bytes_once_and_purges_them(tmp_path):
    w, store, _ = setup(tmp_path)
    fence = answer(w)
    release = store.seal(fence, authority(fence), REQUEST, BYTES, ttl_seconds=30, authority_check=allow)
    assert release.state == "sealed"
    assert store.seal(fence, authority(fence), REQUEST, BYTES, ttl_seconds=30, authority_check=allow) == release
    receiver = Receiver()
    assert store.dispatch(release.release_id, receiver, authority_check=allow) == "dispatched"
    assert store.dispatch(release.release_id, receiver, authority_check=allow) == "already_dispatched"
    assert receiver.received == [(release.release_id, BYTES)]
    conn = sqlite3.connect(w.ledger.path)
    assert conn.execute("SELECT response, response_sha256 FROM releases").fetchone() == (
        None, hashlib.sha256(BYTES).hexdigest())   # bytes purged, digest kept for audit
    conn.close()


@pytest.mark.parametrize("change,reason", [
    (lambda w: w.upsert(draft(2, 2, P)), "stale_fence"),                 # data moved after the answer
    (lambda w: w.set_denied({"synthetic:x"}), "stale_fence"),             # policy moved after the answer
])
def test_seal_refuses_a_fence_that_moved(tmp_path, change, reason):
    w, store, _ = setup(tmp_path)
    fence = answer(w)
    change(w)
    with pytest.raises(ReleaseRefused) as refused:
        store.seal(fence, authority(fence), REQUEST, BYTES, ttl_seconds=30, authority_check=allow)
    assert refused.value.reason == reason
    assert store.pending() == []


def test_seal_binds_one_policy_publisher_and_the_authority_decision(tmp_path):
    w, store, _ = setup(tmp_path)
    fence = answer(w)
    skewed = Authority(T, "synthetic:user:analyst", fence.policy_epoch + 1, 1)
    with pytest.raises(ReleaseRefused, match="authority_epoch"):
        store.seal(fence, skewed, REQUEST, BYTES, ttl_seconds=30, authority_check=allow)
    with pytest.raises(ReleaseRefused, match="authority_withdrawn"):
        store.seal(fence, authority(fence), REQUEST, BYTES, ttl_seconds=30, authority_check=deny)
    assert store.pending() == []


def test_writers_wait_while_the_authority_decides(tmp_path):
    """A revocation racing the seal commits strictly before or strictly after it, never in between."""
    w, store, _ = setup(tmp_path)
    fence = answer(w)
    deciding, done = threading.Event(), threading.Event()
    order = []

    def check():
        deciding.set()
        done.wait(timeout=0.5)       # the revoking writer is blocked meanwhile
        order.append("authority checked")
        return True

    def revoke():
        deciding.wait(timeout=5)
        w.set_denied({"synthetic:res:issue-1"})
        order.append("revoked")

    thread = threading.Thread(target=revoke)
    thread.start()
    release = store.seal(fence, authority(fence), REQUEST, BYTES, ttl_seconds=30, authority_check=check)
    done.set()
    thread.join()
    assert order == ["authority checked", "revoked"]
    with pytest.raises(ReleaseRefused, match="policy_changed"):   # revoked after seal: never sent
        store.dispatch(release.release_id, Receiver(), authority_check=allow)
    assert store.get(release.release_id).state == "voided"


def test_delayed_dispatch_after_the_deadline_is_voided(tmp_path):
    w, store, clock = setup(tmp_path)
    fence = answer(w)
    release = store.seal(fence, authority(fence), REQUEST, BYTES, ttl_seconds=30, authority_check=allow)
    clock.now += timedelta(seconds=31)
    receiver = Receiver()
    with pytest.raises(ReleaseRefused, match="expired"):
        store.dispatch(release.release_id, receiver, authority_check=allow)
    assert receiver.received == []
    with pytest.raises(ReleaseRefused, match="expired"):       # stays voided
        store.dispatch(release.release_id, receiver, authority_check=allow)


def test_delayed_dispatch_rechecks_the_authority(tmp_path):
    w, store, _ = setup(tmp_path)
    fence = answer(w)
    release = store.seal(fence, authority(fence), REQUEST, BYTES, ttl_seconds=30, authority_check=allow)
    with pytest.raises(ReleaseRefused, match="authority_withdrawn"):
        store.dispatch(release.release_id, Receiver(), authority_check=deny)


def test_data_changes_after_the_seal_do_not_void_the_release(tmp_path):
    """The answer is exact at its sealed epoch; later data is a new question, not a revocation."""
    w, store, _ = setup(tmp_path)
    fence = answer(w)
    release = store.seal(fence, authority(fence), REQUEST, BYTES, ttl_seconds=30, authority_check=allow)
    w.upsert(draft(2, 2, P))
    assert store.dispatch(release.release_id, Receiver(), authority_check=allow) == "dispatched"


def test_crash_during_send_is_recovered_with_the_same_bytes_and_id(tmp_path):
    w, store, clock = setup(tmp_path)
    fence = answer(w)
    release = store.seal(fence, authority(fence), REQUEST, BYTES, ttl_seconds=30, authority_check=allow)
    flaky = Receiver(fail_times=1)
    with pytest.raises(ConnectionError):
        store.dispatch(release.release_id, flaky, authority_check=allow)
    assert store.get(release.release_id).state == "dispatching"

    # A new process. Explicit since the closure handoff: the default discards ambiguous deliveries (see
    # test_recovery_discards_an_ambiguous_delivery_and_requires_a_new_seal); this is the opt-in mode,
    # which since Antony's C-17 review (row 6) also has to be enabled on the store.
    restarted = ReleaseStore(Ledger(w.ledger.path), clock=clock, allow_redelivery=True)
    outcome = restarted.recover(flaky, authority_check_for=lambda r: True, redeliver=True)
    assert outcome == {release.release_id: "dispatched"}
    assert flaky.received == [(release.release_id, BYTES)]
    assert restarted.get(release.release_id).attempts == 2


def test_recovery_voids_what_can_no_longer_be_sent(tmp_path):
    w, store, clock = setup(tmp_path)
    fence = answer(w)
    old = store.seal(fence, authority(fence), REQUEST, BYTES, ttl_seconds=5, authority_check=allow)
    fresh = store.seal(fence, authority(fence), REQUEST, BYTES + b" ", ttl_seconds=60, authority_check=allow)
    clock.now += timedelta(seconds=10)
    receiver = Receiver()
    outcome = store.recover(receiver, authority_check_for=lambda r: True)
    assert outcome == {old.release_id: "voided:expired", fresh.release_id: "dispatched"}
    assert receiver.received == [(fresh.release_id, BYTES + b" ")]


def test_tampered_bytes_are_never_sent(tmp_path):
    w, store, _ = setup(tmp_path)
    fence = answer(w)
    release = store.seal(fence, authority(fence), REQUEST, BYTES, ttl_seconds=30, authority_check=allow)
    conn = sqlite3.connect(w.ledger.path)
    conn.execute("UPDATE releases SET response = ?", (b'{"status":"exact","visible_count":99}',))
    conn.commit()
    conn.close()
    with pytest.raises(ReleaseRefused, match="integrity"):
        store.dispatch(release.release_id, Receiver(), authority_check=allow)


def test_restore_rotates_lineage_and_voids_open_releases(tmp_path):
    w, store, clock = setup(tmp_path)
    fence = answer(w)
    release = store.seal(fence, authority(fence), REQUEST, BYTES, ttl_seconds=30, authority_check=allow)
    backup(w.ledger, tmp_path / "b.db")
    restore(tmp_path / "b.db", tmp_path / "r.db")
    restored = ReleaseStore(Ledger(tmp_path / "r.db"), clock=clock)
    with pytest.raises(ReleaseRefused, match="lineage"):
        restored.dispatch(release.release_id, Receiver(), authority_check=allow)
    # A fence taken before the restore can never seal after it, even with equal epochs.
    with pytest.raises(ReleaseRefused, match="stale_fence"):
        restored.seal(fence, authority(fence), REQUEST, BYTES + b"x", ttl_seconds=30, authority_check=allow)


def test_a_failed_seal_writes_nothing(tmp_path):
    w, store, _ = setup(tmp_path)
    fence = answer(w)
    conn = sqlite3.connect(w.ledger.path)
    conn.execute("CREATE TRIGGER no_release BEFORE INSERT ON releases BEGIN SELECT RAISE(ABORT, 'disk'); END")
    conn.commit()
    conn.close()
    with pytest.raises(sqlite3.IntegrityError):
        store.seal(fence, authority(fence), REQUEST, BYTES, ttl_seconds=30, authority_check=allow)
    assert store.pending() == []


def test_recovery_discards_an_ambiguous_delivery_and_requires_a_new_seal(tmp_path):
    """Closure handoff (C-17): after a crash a 'dispatching' release may or may not have reached the
    client. It is voided, never re-sent; the caller evaluates and seals again, which creates a new
    attempt with a new release_id for the same decision."""
    w, store, clock = setup(tmp_path)
    fence = answer(w)
    release = store.seal(fence, authority(fence), REQUEST, BYTES, ttl_seconds=30, authority_check=allow)
    with pytest.raises(ConnectionError):
        store.dispatch(release.release_id, Receiver(fail_times=1), authority_check=allow)
    restarted = ReleaseStore(Ledger(w.ledger.path), clock=clock)
    receiver = Receiver()
    assert restarted.recover(receiver, authority_check_for=lambda r: True) == {
        release.release_id: "voided:ambiguous_after_crash"}
    assert receiver.received == [] and restarted.get(release.release_id).void_reason == "ambiguous_after_crash"
    with pytest.raises(ReleaseRefused, match="ambiguous_after_crash"):
        restarted.dispatch(release.release_id, receiver, authority_check=allow)
    fence = answer(w)                                                    # a new check before retry
    again = restarted.seal(fence, authority(fence), REQUEST, BYTES, ttl_seconds=30, authority_check=allow)
    assert again.release_id != release.release_id and again.state == "sealed"
    assert restarted.seal(fence, authority(fence), REQUEST, BYTES, ttl_seconds=30,
                          authority_check=allow).release_id == again.release_id   # idempotent per attempt
    assert restarted.dispatch(again.release_id, receiver, authority_check=allow) == "dispatched"
    assert receiver.received == [(again.release_id, BYTES)]


def test_sealed_but_never_dispatched_releases_survive_recovery_after_rechecks(tmp_path):
    w, store, clock = setup(tmp_path)
    fence = answer(w)
    release = store.seal(fence, authority(fence), REQUEST, BYTES, ttl_seconds=30, authority_check=allow)
    receiver = Receiver()
    assert ReleaseStore(Ledger(w.ledger.path), clock=clock).recover(
        receiver, authority_check_for=lambda r: True) == {release.release_id: "dispatched"}
    assert receiver.received == [(release.release_id, BYTES)]


# ---------------------------------------------------------------- C-17 amendments (Antony, 15 December 2026)

PROBE = Path(__file__).with_name("release_claim_probe.py")


def refused(call):
    with pytest.raises(ReleaseRefused) as caught:
        call()
    return caught.value.reason


def test_a_claimed_release_cannot_be_claimed_again(tmp_path):
    """Row 7: begin_dispatch used to hand the bytes out again while a release was 'dispatching'."""
    w, store, _ = setup(tmp_path)
    fence = answer(w)
    release = store.seal(fence, authority(fence), REQUEST, BYTES, ttl_seconds=30, authority_check=allow)
    claim = store.claim(release.release_id, authority_check=allow)
    assert claim.payload == BYTES and store.get(release.release_id).state == "dispatching"
    assert refused(lambda: store.claim(release.release_id, authority_check=allow)) == "claimed"
    receiver = Receiver()
    assert refused(lambda: store.dispatch(release.release_id, receiver, authority_check=allow)) == "claimed"
    assert refused(lambda: store.complete(Claim(release.release_id, "forged", BYTES))) == "not_claimed"
    store.complete(claim)
    store.complete(claim)                                                # idempotent for the holder
    assert receiver.received == [] and store.get(release.release_id).state == "dispatched"
    assert store.get(release.release_id).attempts == 1


def test_concurrent_worker_processes_dispatch_a_release_exactly_once(tmp_path):
    """Row 7, multiprocess: eight OS processes on one SQLite ledger race for the same release."""
    w = World(tmp_path / "l.db")
    w.upsert(draft(1, 1, P))
    store = ReleaseStore(w.ledger)                                       # wall clock, like the workers
    fence = answer(w)
    release = store.seal(fence, authority(fence), REQUEST, BYTES, ttl_seconds=600, authority_check=allow)
    go, n = tmp_path / "go", 8
    workers = [subprocess.Popen([sys.executable, str(PROBE), w.ledger.path, release.release_id, str(go),
                                 str(tmp_path / f"ready-{i}")], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True) for i in range(n)]
    try:
        deadline = time.monotonic() + 120
        while not all((tmp_path / f"ready-{i}").exists() for i in range(n)):
            assert time.monotonic() < deadline and all(p.poll() is None for p in workers), "a worker did not start"
            time.sleep(0.01)
        go.touch()
        outputs = [p.communicate(timeout=120) for p in workers]
    finally:
        for p in workers:
            if p.poll() is None:
                p.kill()
    assert all(p.returncode == 0 for p in workers), [err for _, err in outputs]
    results = [json.loads(out) for out, _ in outputs]
    outcomes = [r["outcome"] for r in results]
    assert outcomes.count("dispatched") == 1, outcomes
    assert set(outcomes) <= {"dispatched", "already_dispatched", "refused:claimed"}, outcomes
    assert [payload for r in results for payload in r["sent"]] == [BYTES.decode("utf-8")]
    final = store.get(release.release_id)
    assert final.state == "dispatched" and final.attempts == 1


def test_recovery_leaves_claims_younger_than_the_lease_to_their_worker(tmp_path):
    w, store, clock = setup(tmp_path)
    fence = answer(w)
    live = store.seal(fence, authority(fence), REQUEST, BYTES, ttl_seconds=30, authority_check=allow)
    claim = store.claim(live.release_id, authority_check=allow)          # another worker is sending
    other = ReleaseStore(w.ledger, clock=clock)
    assert other.recover(Receiver(), authority_check_for=lambda r: True,
                         min_claim_age_seconds=60) == {live.release_id: "claimed"}
    store.complete(claim)
    assert store.get(live.release_id).state == "dispatched"
    dead = store.seal(fence, authority(fence), REQUEST, BYTES + b" ", ttl_seconds=300, authority_check=allow)
    store.claim(dead.release_id, authority_check=allow)                  # this worker dies
    clock.now += timedelta(seconds=61)
    assert other.recover(Receiver(), authority_check_for=lambda r: True,
                         min_claim_age_seconds=60) == {dead.release_id: "voided:ambiguous_after_crash"}


def test_redelivery_is_disabled_unless_the_store_enables_it(tmp_path):
    """Row 6 (approved): conservative discard; redelivery only under an approved deduplication protocol."""
    w, store, _ = setup(tmp_path)
    with pytest.raises(ValueError, match="allow_redelivery"):
        store.recover(Receiver(), authority_check_for=lambda r: True, redeliver=True)


def test_the_seal_persists_the_authority_and_recovery_reconstructs_it(tmp_path):
    """Row 4: tenant, principal, scope, policy lineage, committed policy epoch and ACL observations are
    persisted; the resolver generation is metadata, not identity."""
    w, store, clock = setup(tmp_path)
    w.m.publish_permission_snapshot(T, "acl:demo", "tenant-acl", ["synthetic:res:other"])
    fence = answer(w)
    release = store.seal(fence, authority(fence, generation=7), REQUEST, BYTES, ttl_seconds=30,
                         authority_check=allow)
    bound = release.authority
    assert (bound.tenant, bound.principal_id, bound.policy_epoch, bound.scope, bound.generation) == (
        T, "synthetic:user:analyst", fence.policy_epoch, ("synthetic:res:issue-1",), 7)
    assert bound.policy_lineage == w.ledger.policy_lineage_id != w.ledger.lineage_id
    assert bound.acl_certification.startswith("acl:")
    assert store.seal(fence, authority(fence, generation=8), REQUEST, BYTES, ttl_seconds=30,
                      authority_check=allow).release_id == release.release_id   # same decision
    seen = []
    restarted = ReleaseStore(Ledger(w.ledger.path), clock=clock)
    assert restarted.recover(Receiver(), authority_check_for=lambda r: seen.append(r.authority) or True) == {
        release.release_id: "dispatched"}
    assert seen == [bound]


def test_a_tampered_authority_record_is_never_sent(tmp_path):
    w, store, _ = setup(tmp_path)
    fence = answer(w)
    release = store.seal(fence, authority(fence), REQUEST, BYTES, ttl_seconds=30, authority_check=allow)
    conn = sqlite3.connect(w.ledger.path)
    conn.execute("UPDATE releases SET scope = ?", ('["synthetic:res:everything"]',))
    conn.commit()
    conn.close()
    assert store.get(release.release_id).authority is None
    assert refused(lambda: store.dispatch(release.release_id, Receiver(), authority_check=allow)) == "integrity"


def test_a_pin_naming_another_policy_lineage_or_acl_state_cannot_seal(tmp_path):
    w, store, _ = setup(tmp_path)
    fence = answer(w)
    pin = authority(fence)
    assert refused(lambda: store.seal(fence, replace(pin, policy_lineage="policy:other"), REQUEST, BYTES,
                                      ttl_seconds=30, authority_check=allow)) == "policy_lineage"
    assert refused(lambda: store.seal(fence, replace(pin, acl_certification="acl:other"), REQUEST, BYTES,
                                      ttl_seconds=30, authority_check=allow)) == "acl_certification"
    assert store.pending() == []
    assert store.seal(fence, replace(pin, policy_lineage=w.ledger.policy_lineage_id), REQUEST, BYTES,
                      ttl_seconds=30, authority_check=allow).state == "sealed"


def test_after_a_restore_an_old_policy_pin_is_refused_even_with_equal_epochs(tmp_path):
    """Row 2: an independent policy authority lineage; restore rotates it with the data lineage."""
    w, store, clock = setup(tmp_path)
    fence = answer(w)
    old_pin = replace(authority(fence), policy_lineage=w.ledger.policy_lineage_id)
    backup(w.ledger, tmp_path / "b.db")
    restore(tmp_path / "b.db", tmp_path / "r.db")
    with Ledger(tmp_path / "r.db") as restored:
        current = Maintenance(restored).fence(T)
        assert (current.data_epoch, current.policy_epoch) == (fence.data_epoch, fence.policy_epoch)
        assert restored.policy_lineage_id != w.ledger.policy_lineage_id
        assert refused(lambda: ReleaseStore(restored, clock=clock).seal(
            current, old_pin, REQUEST, BYTES, ttl_seconds=30, authority_check=allow)) == "policy_lineage"


def test_rotating_the_policy_lineage_invalidates_pins_evidence_and_releases(tmp_path):
    """Row 2: the policy lineage changes independently of the data lineage."""
    w, store, _ = setup(tmp_path)
    w.compile("k", CountOpenHighPriorityQuery(P))
    fence = answer(w)
    release = store.seal(fence, authority(fence), REQUEST, BYTES, ttl_seconds=30, authority_check=allow)
    data_lineage, before = w.ledger.lineage_id, w.ledger.policy_lineage_id
    result = w.m.rotate_policy_lineage("policy authority re-bootstrapped")
    assert w.ledger.lineage_id == data_lineage
    assert w.ledger.policy_lineage_id == result["policy_lineage"] != before
    assert result["policy_epochs"][T] == fence.policy_epoch + 1 and result["voided_releases"] == 1
    assert store.get(release.release_id).void_reason == "policy_lineage"
    assert w.state("k") == "DIRTY" and w.m.reusable(T, "k") is None
    assert any(i["reason"] == "policy_lineage" for i in w.m.invalidations(T))
    assert refused(lambda: store.seal(fence, authority(fence), REQUEST, BYTES + b"x", ttl_seconds=30,
                                      authority_check=allow)) == "stale_fence"


def test_retrying_a_sealed_decision_rechecks_eligibility_and_never_renews_it(tmp_path):
    """Row 8: an existing-release retry is neither a bypass nor a renewed authorization."""
    w, store, clock = setup(tmp_path)
    fence = answer(w)
    release = store.seal(fence, authority(fence), REQUEST, BYTES, ttl_seconds=30, authority_check=allow)
    assert refused(lambda: store.seal(fence, authority(fence), REQUEST, BYTES, ttl_seconds=30,
                                      authority_check=deny)) == "authority_withdrawn"
    clock.now += timedelta(seconds=20)
    again = store.seal(fence, authority(fence), REQUEST, BYTES, ttl_seconds=30, authority_check=allow)
    assert again == release and again.dispatch_deadline_us == release.dispatch_deadline_us
    w.upsert(draft(2, 2, P))
    assert refused(lambda: store.seal(fence, authority(fence), REQUEST, BYTES, ttl_seconds=30,
                                      authority_check=allow)) == "stale_fence"
    assert store.get(release.release_id).state == "sealed"               # the sealed release is untouched


def test_public_view_exposes_no_void_reason_or_authority(tmp_path):
    """Row 8: public responses are sanitized."""
    w, store, _ = setup(tmp_path)
    fence = answer(w)
    release = store.seal(fence, authority(fence), REQUEST, BYTES, ttl_seconds=30, authority_check=allow)
    assert release.public() == {"release_id": release.release_id, "status": "pending"}
    refused(lambda: store.dispatch(release.release_id, Receiver(), authority_check=deny))
    assert store.get(release.release_id).public() == {"release_id": release.release_id, "status": "withdrawn"}
    delivered = store.seal(fence, authority(fence), REQUEST, BYTES + b" ", ttl_seconds=30, authority_check=allow)
    store.dispatch(delivered.release_id, Receiver(), authority_check=allow)
    assert store.get(delivered.release_id).public() == {"release_id": delivered.release_id, "status": "delivered"}


@pytest.mark.parametrize("publish", [
    lambda w: w.m.publish_permission_snapshot(T, "acl:demo", "tenant-acl", ["synthetic:res:issue-1"]),
    lambda w: w.m.apply_policy_change(T, "synthetic:policy:revoke", {"deny": ["synthetic:res:issue-1"]}),
], ids=["acl_observation", "policy_change"])
def test_every_policy_publisher_is_ordered_against_the_seal(tmp_path, publish):
    """Rows 1 and 3: each policy publisher commits strictly before or after the seal, never between the
    authority decision and the commit."""
    w, store, _ = setup(tmp_path)
    fence = answer(w)
    deciding, done, order = threading.Event(), threading.Event(), []

    def check():
        deciding.set()
        done.wait(timeout=0.5)
        order.append("authority checked")
        return True

    def revoke():
        deciding.wait(timeout=5)
        publish(w)
        order.append("published")

    thread = threading.Thread(target=revoke)
    thread.start()
    release = store.seal(fence, authority(fence), REQUEST, BYTES, ttl_seconds=30, authority_check=check)
    done.set()
    thread.join()
    assert order == ["authority checked", "published"]
    assert refused(lambda: store.dispatch(release.release_id, Receiver(), authority_check=allow)) == "policy_changed"


def test_an_evidence_bound_release_is_voided_when_its_evidence_changes(tmp_path):
    """Antony's extension: delayed dispatch can require certified equivalence through A2 evidence."""
    w, store, _ = setup(tmp_path)
    w.compile("k", CountOpenHighPriorityQuery(P))
    fence = answer(w)
    bound = store.seal(fence, authority(fence), REQUEST, BYTES, ttl_seconds=30, authority_check=allow,
                       evidence_key="k")
    unbound = store.seal(fence, authority(fence), REQUEST, BYTES, ttl_seconds=30, authority_check=allow)
    assert bound.release_id != unbound.release_id
    w.upsert(draft(2, 2, P))                                             # changes the answer: A2 dirties k
    assert w.state("k") == "DIRTY"
    assert refused(lambda: store.dispatch(bound.release_id, Receiver(), authority_check=allow)) == "evidence_changed"
    assert store.dispatch(unbound.release_id, Receiver(), authority_check=allow) == "dispatched"   # default kept


def test_an_evidence_bound_release_survives_an_unrelated_change(tmp_path):
    w, store, _ = setup(tmp_path)
    w.compile("k", CountOpenHighPriorityQuery(P))
    fence = answer(w)
    release = store.seal(fence, authority(fence), REQUEST, BYTES, ttl_seconds=30, authority_check=allow,
                         evidence_key="k")
    w.upsert(draft(4, 4, Q))                                             # another project: k stays READY
    assert w.state("k") == "READY"
    assert store.dispatch(release.release_id, Receiver(), authority_check=allow) == "dispatched"


def test_sealing_against_evidence_that_is_not_reusable_is_refused(tmp_path):
    w, store, _ = setup(tmp_path)
    fence = answer(w)
    assert refused(lambda: store.seal(fence, authority(fence), REQUEST, BYTES, ttl_seconds=30,
                                      authority_check=allow, evidence_key="missing")) == "evidence_not_reusable"
    assert store.pending() == []
