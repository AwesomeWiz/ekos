"""C-17 (proposed): sealed release of exact response bytes, delayed dispatch and crash recovery."""

import hashlib
import sqlite3
import threading
from datetime import datetime, timedelta, timezone

import pytest

from test_maintenance_a2 import P, T, World, draft
from tide.issue_model import CountOpenHighPriorityQuery
from tide.ops import backup, restore
from tide.release import Authority, ReleaseRefused, ReleaseStore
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

    restarted = ReleaseStore(Ledger(w.ledger.path), clock=clock)        # a new process
    # Explicit since the closure handoff: the default now discards ambiguous deliveries (see
    # test_recovery_discards_an_ambiguous_delivery_and_requires_a_new_seal); this is the opt-in mode.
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
