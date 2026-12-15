"""C-17 (proposed, Arnold + Antony): durable release of exact response bytes.

One ``seal`` transaction binds, while every ledger writer is excluded (``BEGIN IMMEDIATE``):

* the ledger fence the answer was computed under (lineage, data, policy, coverage, mapping);
* the caller's pinned authority (principal, policy epoch, resolver generation, scope), whose
  policy epoch must equal the ledger's, so there is ONE policy publisher;
* the authority decision itself (``authority_check``, e.g. Antony's ``PinnedRead.fence`` under its
  lock; it must not do network I/O, because it runs inside the write transaction);
* the exact response bytes, by SHA-256,

to a durable, deterministic ``release_id``. Nothing is sent inside the transaction.

Dispatch is a separate step that may happen later (delayed dispatch, crash recovery):

    sealed --begin_dispatch--> dispatching --complete_dispatch--> dispatched
       \\                           |
        +--------> voided <--------+   (expired | lineage | policy_changed | authority_withdrawn | integrity)

``begin_dispatch`` rechecks lineage, deadline, the ledger policy epoch and the authority, and verifies
the stored bytes against the sealed digest. A release found in ``dispatching`` after a crash is
re-sent with the same bytes and the same ``release_id`` (the receiver deduplicates by id), after the
same rechecks. Authorization precedes network handoff. The receiver must deduplicate retries. Response bytes
are deleted once a release is dispatched or voided; only the digest remains.

Policy at dispatch is deliberately strict: ANY tenant policy-epoch change after the seal voids the
release, and the caller must re-evaluate under a new pin. This may void releases that an
authority-specific recheck would allow; relaxing it needs Antony's per-principal policy generation.
"""

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone

from .certified_acl import acquire, digest
from .model import Principal
from .visibility import ReadUnavailable
from .store import Fence, Ledger, LedgerError, ReadView
from .store_codec import canonical, to_us

VOID_REASONS = ("expired", "lineage", "policy_changed", "authority_withdrawn", "integrity")


class ReleaseRefused(LedgerError):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True, slots=True)
class Authority:
    """The pinned authority an answer was produced under (C-06 / C-17)."""

    tenant: str
    principal_id: str
    policy_epoch: int
    generation: int            # resolver snapshot generation (Antony's PinnedRead._generation)
    scope: tuple[str, ...] = ()  # task scope resources, sorted

    def digest(self) -> str:
        return hashlib.sha256(canonical([self.tenant, self.principal_id, self.policy_epoch, self.generation,
                                         sorted(self.scope)]).encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class Release:
    release_id: str
    tenant: str
    state: str
    response_sha256: str
    sealed_epoch: int
    dispatch_deadline_us: int
    attempts: int
    void_reason: str | None


def release_id_for(fence: Fence, authority: Authority, request_digest: str, response_sha256: str) -> str:
    return "rel:" + hashlib.sha256(canonical([
        fence.tenant, fence.lineage_id, fence.data_epoch, fence.policy_epoch, fence.coverage_generation,
        fence.mapping_generation, authority.digest(), request_digest, response_sha256]).encode("utf-8")).hexdigest()


def _release(row) -> Release:
    return Release(row["release_id"], row["tenant"], row["state"], row["response_sha256"], row["sealed_epoch"],
                   row["dispatch_deadline_us"], row["attempts"], row["void_reason"])


class ReleaseStore:
    def __init__(self, ledger: Ledger, *, clock: Callable[[], datetime] | None = None):
        self.ledger = ledger
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    def _now(self) -> int:
        return to_us(self.clock())

    # ------------------------------------------------------------ seal

    def seal(self, fence: Fence, authority: Authority, request_digest: str, response: bytes, *,
             ttl_seconds: float, authority_check: Callable[[], bool],
             binding: str | None = None) -> Release:
        if not isinstance(response, (bytes, bytearray)):
            raise TypeError("A release seals exact response bytes.")
        if authority.tenant != fence.tenant:
            raise ReleaseRefused("authority_tenant")
        response = bytes(response)
        digest = hashlib.sha256(response).hexdigest()
        if request_digest.startswith("a3:") != (binding is not None):
            raise ReleaseRefused("missing_binding")
        rid = release_id_for(fence, authority, request_digest, digest)
        with self.ledger._write() as conn:
            now = self._now()
            existing = conn.execute("SELECT * FROM releases WHERE release_id = ?", (rid,)).fetchone()
            lineage = conn.execute("SELECT lineage_id FROM ledger_meta").fetchone()[0]
            current = ReadView(conn, fence.tenant, lineage, 0).fence()
            if current != fence:
                raise ReleaseRefused("stale_fence")
            if authority.policy_epoch != current.policy_epoch:
                raise ReleaseRefused("authority_epoch")
            if not authority_check():  # writers are excluded while the authority decides
                raise ReleaseRefused("authority_withdrawn")
            if binding is not None and not self._bound(conn, current, authority.principal_id, binding,
                                                       request_digest, authority.digest(), digest, rid):
                raise ReleaseRefused("authority_withdrawn")
            if existing is not None:
                return _release(existing)
            deadline = now + int(ttl_seconds * 1_000_000)
            if binding is not None:
                deadline = min(deadline, json.loads(binding)["expires_us"])
                if deadline <= self._now():
                    raise ReleaseRefused("expired")
            head = conn.execute("SELECT COALESCE(MAX(epoch), 0) FROM commits").fetchone()[0]
            conn.execute(
                "INSERT INTO releases (release_id, tenant, principal_id, lineage_id, data_epoch, policy_epoch, "
                "coverage_generation, mapping_generation, authority_digest, request_digest, response_sha256, "
                "response, sealed_epoch, sealed_at_us, dispatch_deadline_us, state, authorization_binding) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'sealed', ?)",
                (rid, fence.tenant, authority.principal_id, lineage, fence.data_epoch, fence.policy_epoch,
                 fence.coverage_generation, fence.mapping_generation, authority.digest(), request_digest, digest,
                 bytes(response), head, now, deadline, binding))
            return _release(conn.execute("SELECT * FROM releases WHERE release_id = ?", (rid,)).fetchone())

    # ------------------------------------------------------------ dispatch

    def _void(self, conn, release_id: str, reason: str) -> None:
        conn.execute("UPDATE releases SET state = 'voided', void_reason = ?, response = NULL, authorization_binding = NULL, finished_at_us = ? "
                     "WHERE release_id = ?", (reason, self._now(), release_id))

    def _bound(self, conn, current, subject, binding, request, authority_digest, payload_hash, rid):
        """Authenticate the exact sealed tuple inside the same writer section on every attempt."""
        try:
            record = json.loads(binding)
            if request != "a3:" + digest(record) or self._now() >= record["expires_us"]:
                return False
            if record["latest_head"] is not None:
                head = conn.execute("SELECT COALESCE(MAX(epoch), 0) FROM commits").fetchone()[0]
                if record["latest_head"] != head:
                    return False
            view = ReadView(conn, current.tenant, current.lineage_id, 0)
            pin = acquire(view, Principal(current.tenant, subject), record["scopes"], self._now())
            if pin.policy_digest != record["policy_digest"]:
                return False
            pin.require(record["resources"], self._now())
            authority = Authority(current.tenant, subject, current.policy_epoch, record["generation"],
                                  tuple(record["resources"]))
            return (authority.digest() == authority_digest
                    and release_id_for(current, authority, request, payload_hash) == rid)
        except (TypeError, ValueError, KeyError, ReadUnavailable):
            return False

    def _recheck(self, conn, row, authority_check: Callable[[], bool]) -> str | None:
        lineage = conn.execute("SELECT lineage_id FROM ledger_meta").fetchone()[0]
        if row["lineage_id"] != lineage:
            return "lineage"
        if self._now() >= row["dispatch_deadline_us"]:
            return "expired"
        current = ReadView(conn, row["tenant"], lineage, 0).fence()
        if current.policy_epoch != row["policy_epoch"]:
            return "policy_changed"
        if row["response"] is None or hashlib.sha256(bytes(row["response"])).hexdigest() != row["response_sha256"]:
            return "integrity"
        if row["authorization_binding"] is not None or row["request_digest"].startswith("a3:"):
            if not self._bound(conn, current, row["principal_id"], row["authorization_binding"],
                               row["request_digest"], row["authority_digest"], row["response_sha256"],
                               row["release_id"]):
                return "authority_withdrawn"
        if not authority_check():
            return "authority_withdrawn"
        return None

    def begin_dispatch(self, release_id: str, *, authority_check: Callable[[], bool],
                       recipient: Principal | None = None) -> bytes | None:
        """Return the exact sealed bytes to send, or None if already dispatched. Raises ReleaseRefused
        (after durably voiding) if the release may no longer be sent."""
        reason = None
        with self.ledger._write() as conn:
            row = conn.execute("SELECT * FROM releases WHERE release_id = ?", (release_id,)).fetchone()
            if row is None:
                raise ReleaseRefused("unknown_release")
            if recipient is None and (row["request_digest"].startswith("a3:") or row["authorization_binding"]):
                raise ReleaseRefused("recipient_required")
            if recipient is not None and (recipient.tenant != row["tenant"]
                                          or recipient.principal_id != row["principal_id"]
                                          or not row["request_digest"].startswith("a3:")):
                raise ReleaseRefused("wrong_recipient")
            if row["state"] == "dispatched":
                return None
            if row["state"] == "voided":
                raise ReleaseRefused(row["void_reason"])
            reason = self._recheck(conn, row, authority_check)
            if reason is None:
                conn.execute("UPDATE releases SET state = 'dispatching', attempts = attempts + 1 WHERE release_id = ?",
                             (release_id,))
                return bytes(row["response"])
            self._void(conn, release_id, reason)
        raise ReleaseRefused(reason)

    def complete_dispatch(self, release_id: str) -> None:
        with self.ledger._write() as conn:
            row = conn.execute("SELECT state FROM releases WHERE release_id = ?", (release_id,)).fetchone()
            if row is None or row["state"] not in ("dispatching", "dispatched"):
                raise ReleaseRefused("not_dispatching")
            conn.execute("UPDATE releases SET state = 'dispatched', response = NULL, authorization_binding = NULL, finished_at_us = ? "
                         "WHERE release_id = ? AND state = 'dispatching'", (self._now(), release_id))

    def dispatch(self, release_id: str, send: Callable[[str, bytes], None], *,
                 authority_check: Callable[[], bool]) -> str:
        """begin -> send(release_id, bytes) -> complete. If ``send`` raises, the release stays
        'dispatching' and ``recover`` re-sends the same bytes under the same id."""
        payload = self.begin_dispatch(release_id, authority_check=authority_check)
        if payload is None:
            return "already_dispatched"
        send(release_id, payload)
        self.complete_dispatch(release_id)
        return "dispatched"

    # ------------------------------------------------------------ recovery

    def pending(self) -> list[Release]:
        conn = self.ledger._connect()
        try:
            return [_release(r) for r in conn.execute(
                "SELECT * FROM releases WHERE state IN ('sealed', 'dispatching') ORDER BY sealed_at_us, release_id")]
        finally:
            conn.close()

    def recover(self, send: Callable[[str, bytes], None], *,
                authority_check_for: Callable[[Release], bool]) -> dict[str, str]:
        """After a restart: re-dispatch every open release that still passes the rechecks, void the rest."""
        outcome = {}
        for release in self.pending():
            try:
                outcome[release.release_id] = self.dispatch(
                    release.release_id, send, authority_check=lambda r=release: authority_check_for(r))
            except ReleaseRefused as refused:
                if refused.reason == "recipient_required":
                    outcome[release.release_id] = "pending:recipient_required"
                    continue
                outcome[release.release_id] = f"voided:{refused.reason}"
        return outcome

    def get(self, release_id: str) -> Release | None:
        conn = self.ledger._connect()
        try:
            row = conn.execute("SELECT * FROM releases WHERE release_id = ?", (release_id,)).fetchone()
        finally:
            conn.close()
        return None if row is None else _release(row)


__all__ = ["Authority", "Release", "ReleaseRefused", "ReleaseStore", "VOID_REASONS",
           "release_id_for"]
