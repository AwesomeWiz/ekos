"""C-17 (Arnold + Antony): durable release of exact response bytes.

Antony reviewed the eight decisions on 15 December 2026: rows 5 (policy change during delayed
dispatch) and 6 (crash recovery) approved; rows 1-4, 7 and 8 amended. This module implements the
storage side of those amendments. What remains on the A3 side is listed in
docs/phase2-closure-arnold.md §10.

Seal. One ``BEGIN IMMEDIATE`` transaction excludes every ledger writer, including every policy publisher
(``Maintenance.apply_policy_change``, ``publish_permission_snapshot`` and ``rotate_policy_lineage`` all
write under the same lock), then, in this order:

1. rechecks the full fence (data lineage, data, policy, coverage, mapping);
2. requires the pinned authority's policy epoch to equal the ledger's committed policy epoch (one
   policy authority; a resolver-only policy transition shows up here as a mismatch);
3. binds the policy authority lineage and the identity of the tenant's committed ACL observations. A
   pin that names other values is refused, even when every epoch is equal;
4. if ``evidence_key`` names an A2 evidence entry, requires it to be reusable now;
5. runs the caller's authority decision (``authority_check``, e.g. ``lambda: session.pin.fence(task)``).
   It must be local and non-blocking: no network I/O and no nested ledger write;
6. stores the exact response bytes and the durable authority record under a deterministic id.

Every policy publisher waits for this lock, so the authority decision stays valid through the commit.
The checks run on every call: retrying a seal never bypasses them. A retry that finds the same decision
already sealed returns that release unchanged (same deadline); it is not a renewed authorization.

Dispatch is a separate decision, possibly much later:

    sealed --claim--> dispatching --complete--> dispatched
       \\                 |
        +--> voided <-----+

``claim`` moves a release from ``sealed`` to ``dispatching`` for exactly one worker, after rechecking the
data lineage, the policy lineage, the deadline, the policy epoch, the ACL observations, the bound
evidence (if any), the stored bytes against their digest and the authority. It records the dispatch
decision and returns a claim token with the bytes. A ``dispatching`` release can never be claimed
again, and ``complete`` needs the token. Response bytes are deleted once a release is dispatched or
voided; only the digest remains.

Crash recovery (row 6, approved). A ``dispatching`` release found by ``recover`` is ambiguous (the
client may or may not have received it): it is voided (``ambiguous_after_crash``) and the caller must
evaluate and seal again, which creates a new attempt with a new ``release_id``. ``min_claim_age_seconds``
spares claims younger than a lease, so recovery can run while other workers are alive. Redelivery of
the same bytes under the same id is disabled unless the store is created with ``allow_redelivery=True``,
which is only for a separately approved receiver-deduplication protocol. ``sealed`` releases were never
handed out and are dispatched after the normal rechecks.

Policy at dispatch (row 5, approved). ANY tenant policy-epoch change after the seal voids the release.

Public responses (row 8). ``Release.public()`` exposes the release id and a coarse status only. Void
reasons, refusal reasons and authority details are internal.
"""

import hashlib
import json
import uuid
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timezone

from .certified_acl import acquire, digest as binding_digest
from .model import Principal
from .visibility import ReadUnavailable
from .store import Fence, Ledger, LedgerError, ReadView, policy_lineage
from .store_codec import canonical, to_us

VOID_REASONS = ("expired", "lineage", "policy_lineage", "policy_changed", "authority_withdrawn", "integrity",
                "evidence_changed", "authority_unbound", "ambiguous_after_crash")
PUBLIC_STATUS = {"sealed": "pending", "dispatching": "pending", "dispatched": "delivered", "voided": "withdrawn"}


class ReleaseRefused(LedgerError):
    """``reason`` is internal (logs, audit); never return it to a client (row 8)."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True, slots=True)
class Authority:
    """The pinned authority an answer was produced under (C-06 / C-17, row 4).

    Identity, bound and persisted: tenant, principal, effective scope, policy authority lineage,
    committed policy epoch and the ACL observations relied on. ``generation`` (the resolver snapshot
    generation) is supplementary validation metadata, not identity. A caller may leave
    ``policy_lineage`` and ``acl_certification`` as None; the seal then binds the ledger's committed
    values under its lock. Values given by the caller must match them.
    """

    tenant: str
    principal_id: str
    policy_epoch: int
    generation: int | None = None
    scope: tuple[str, ...] = ()
    policy_lineage: str | None = None
    acl_certification: str | None = None

    def digest(self) -> str:
        return hashlib.sha256(canonical([self.tenant, self.principal_id, self.policy_epoch, sorted(self.scope),
                                         self.policy_lineage, self.acl_certification]).encode("utf-8")).hexdigest()

    def bound(self, policy_lineage_id: str, acl: str) -> "Authority":
        return replace(self, scope=tuple(sorted(self.scope)), policy_lineage=policy_lineage_id, acl_certification=acl)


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
    authority: Authority | None = None   # reconstructed from the durable record; None if it cannot be
    claimed_at_us: int | None = None

    def public(self) -> dict:
        """All an API may return about a release (row 8)."""
        return {"release_id": self.release_id, "status": PUBLIC_STATUS[self.state]}


@dataclass(frozen=True, slots=True)
class Claim:
    """The exclusive right to send one release once (row 7)."""

    release_id: str
    token: str
    payload: bytes


def acl_certification(conn, tenant: str) -> str:
    """Identity of the tenant's committed ACL observations (source, scope, observation, epoch), read on
    the caller's connection. Which observations make ACL coverage complete is A3's judgment (Antony);
    this binds what the authority relied on."""
    rows = conn.execute("SELECT source_instance, scope_id, value, updated_epoch FROM connector_cursors "
                        "WHERE tenant = ? AND name = 'acl' ORDER BY source_instance, scope_id", (tenant,)).fetchall()
    return "acl:" + hashlib.sha256(canonical([list(r) for r in rows]).encode("utf-8")).hexdigest()


def release_id_for(fence: Fence, authority: Authority, request_digest: str, response_sha256: str,
                   evidence_key: str | None = None) -> str:
    """The decision key: identical for the same fence, bound authority, request, bytes and evidence
    binding. It is the ``release_id`` of the first attempt; later attempts derive their own id."""
    parts = [fence.tenant, fence.lineage_id, fence.data_epoch, fence.policy_epoch, fence.coverage_generation,
             fence.mapping_generation, authority.digest(), request_digest, response_sha256]
    if evidence_key is not None:
        parts.append(["evidence", evidence_key])
    return "rel:" + hashlib.sha256(canonical(parts).encode("utf-8")).hexdigest()


def attempt_id(decision_key: str, attempt: int) -> str:
    if attempt == 1:
        return decision_key
    return "rel:" + hashlib.sha256(f"{decision_key}#{attempt}".encode("utf-8")).hexdigest()


def _authority(row) -> tuple[Authority | None, str | None]:
    """Reconstruct the durable authority binding: (authority, None) or (None, void reason)."""
    if row["policy_lineage_id"] is None or row["scope"] is None:
        return None, "authority_unbound"          # a pre-0007 release: the binding cannot be reconstructed
    try:
        scope = json.loads(row["scope"])
        if type(scope) is not list or any(type(r) is not str for r in scope):
            return None, "integrity"
    except (TypeError, ValueError):
        return None, "integrity"
    authority = Authority(row["tenant"], row["principal_id"], row["policy_epoch"], row["resolver_generation"],
                          tuple(scope), row["policy_lineage_id"], row["acl_certification"])
    if authority.digest() != row["authority_digest"]:
        return None, "integrity"
    return authority, None


def _release(row) -> Release:
    return Release(row["release_id"], row["tenant"], row["state"], row["response_sha256"], row["sealed_epoch"],
                   row["dispatch_deadline_us"], row["attempts"], row["void_reason"], _authority(row)[0],
                   row["claimed_at_us"])


class ReleaseStore:
    def __init__(self, ledger: Ledger, *, clock: Callable[[], datetime] | None = None,
                 allow_redelivery: bool = False):
        self.ledger = ledger
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.allow_redelivery = allow_redelivery

    def _now(self) -> int:
        return to_us(self.clock())

    def now(self) -> int:
        """The store's trusted clock in UTC microseconds: the same clock seal, claim and recovery use.

        Supported public interface. Callers that need the release clock (authority expiry checks, pin
        ``require``) use this instead of the private ``_now``; behaviour is identical."""
        return self._now()

    def _evidence_problem(self, conn, tenant: str, key: str, fence: Fence) -> bool:
        """True unless the A2 entry is reusable now: READY, same lineage, current policy, coverage and
        mapping generations, not expired. A2's dependency tracking then certifies that no relevant data,
        coverage, mapping or temporal change happened since it was computed."""
        row = conn.execute("SELECT state, lineage_id, policy_epoch, coverage_generation, mapping_generation, "
                           "expires_at FROM evidence WHERE tenant = ? AND canonical_key = ?", (tenant, key)).fetchone()
        return (row is None or row["state"] != "READY" or row["lineage_id"] != fence.lineage_id
                or (row["policy_epoch"], row["coverage_generation"], row["mapping_generation"])
                != (fence.policy_epoch, fence.coverage_generation, fence.mapping_generation)
                or (row["expires_at"] is not None and self._now() >= row["expires_at"]))

    def _bound(self, conn, current, authority, binding, request, payload_hash, key):
        """Reacquire the exact certified authority inside the writer transaction."""
        try:
            record = json.loads(binding)
            if request != "a3:" + binding_digest(record) or self._now() >= record["expires_us"]:
                return False
            if record["latest_head"] is not None:
                head = conn.execute("SELECT COALESCE(MAX(epoch), 0) FROM commits").fetchone()[0]
                if record["latest_head"] != head:
                    return False
            view = ReadView(conn, current.tenant, current.lineage_id, 0)
            user = Principal(current.tenant, authority.principal_id)
            pin = acquire(view, user, record["scopes"], self._now())
            if (pin.policy_digest != record["policy_digest"] or pin.lineage != authority.policy_lineage
                    or tuple(record["resources"]) != authority.scope or record["generation"] != authority.generation):
                return False
            pin.require(authority.scope, self._now())
            return release_id_for(current, authority, request, payload_hash) == key
        except (TypeError, ValueError, KeyError, ReadUnavailable):
            return False

    # ------------------------------------------------------------ seal

    def seal(self, fence: Fence, authority: Authority, request_digest: str, response: bytes, *,
             ttl_seconds: float, authority_check: Callable[[], bool], evidence_key: str | None = None,
             binding: str | None = None) -> Release:
        if not isinstance(response, (bytes, bytearray)):
            raise TypeError("A release seals exact response bytes.")
        if authority.tenant != fence.tenant:
            raise ReleaseRefused("authority_tenant")
        if request_digest.startswith("a3:") != (binding is not None):
            raise ReleaseRefused("missing_binding")
        response = bytes(response)
        digest = hashlib.sha256(response).hexdigest()
        with self.ledger._write() as conn:
            # Eligibility first, on every call (row 8): a retry never bypasses these checks.
            lineage = conn.execute("SELECT lineage_id FROM ledger_meta").fetchone()[0]
            current = ReadView(conn, fence.tenant, lineage, 0).fence()
            if current != fence:
                raise ReleaseRefused("stale_fence")
            if authority.policy_epoch != current.policy_epoch:
                raise ReleaseRefused("authority_epoch")
            plineage, acl = policy_lineage(conn), acl_certification(conn, fence.tenant)
            if authority.policy_lineage not in (None, plineage):
                raise ReleaseRefused("policy_lineage")
            if authority.acl_certification not in (None, acl):
                raise ReleaseRefused("acl_certification")
            if evidence_key is not None and self._evidence_problem(conn, fence.tenant, evidence_key, current):
                raise ReleaseRefused("evidence_not_reusable")
            if not authority_check():  # every writer, policy publishers included, waits meanwhile
                raise ReleaseRefused("authority_withdrawn")
            bound = authority.bound(plineage, acl)
            key = release_id_for(fence, bound, request_digest, digest, evidence_key)
            now = self._now()
            deadline = now + int(ttl_seconds * 1_000_000)
            if binding is not None:
                if not self._bound(conn, current, bound, binding, request_digest, digest, key):
                    raise ReleaseRefused("authority_withdrawn")
                deadline = min(deadline, json.loads(binding)["expires_us"])
                if deadline <= self._now():
                    raise ReleaseRefused("expired")
            attempts = conn.execute("SELECT * FROM releases WHERE COALESCE(decision_key, release_id) = ? "
                                    "ORDER BY attempt DESC", (key,)).fetchall()
            if attempts and attempts[0]["state"] != "voided":
                return _release(attempts[0])  # the same decision, already sealed: unchanged, not renewed
            attempt = (attempts[0]["attempt"] + 1) if attempts else 1
            rid = attempt_id(key, attempt)
            head = conn.execute("SELECT COALESCE(MAX(epoch), 0) FROM commits").fetchone()[0]
            conn.execute(
                "INSERT INTO releases (release_id, tenant, principal_id, lineage_id, data_epoch, policy_epoch, "
                "coverage_generation, mapping_generation, authority_digest, request_digest, response_sha256, "
                "response, sealed_epoch, sealed_at_us, dispatch_deadline_us, state, decision_key, attempt, "
                "policy_lineage_id, scope, acl_certification, resolver_generation, evidence_key, authorization_binding) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'sealed', ?, ?, ?, ?, ?, ?, ?, ?)",
                (rid, fence.tenant, bound.principal_id, lineage, fence.data_epoch, fence.policy_epoch,
                 fence.coverage_generation, fence.mapping_generation, bound.digest(), request_digest, digest,
                 bytes(response), head, now, deadline, key, attempt,
                 plineage, canonical(list(bound.scope)), acl, bound.generation, evidence_key, binding))
            return _release(conn.execute("SELECT * FROM releases WHERE release_id = ?", (rid,)).fetchone())

    # ------------------------------------------------------------ dispatch

    def _void(self, conn, release_id: str, reason: str) -> None:
        conn.execute("UPDATE releases SET state = 'voided', void_reason = ?, response = NULL, authorization_binding = NULL, finished_at_us = ? "
                     "WHERE release_id = ?", (reason, self._now(), release_id))

    def _recheck(self, conn, row, authority_check: Callable[[], bool]) -> str | None:
        lineage = conn.execute("SELECT lineage_id FROM ledger_meta").fetchone()[0]
        if row["lineage_id"] != lineage:
            return "lineage"
        authority, problem = _authority(row)
        if problem is not None:
            return problem
        if authority.policy_lineage != policy_lineage(conn):
            return "policy_lineage"
        if self._now() >= row["dispatch_deadline_us"]:
            return "expired"
        current = ReadView(conn, row["tenant"], lineage, 0).fence()
        if current.policy_epoch != row["policy_epoch"]:
            return "policy_changed"
        if acl_certification(conn, row["tenant"]) != authority.acl_certification:
            return "policy_changed"
        if row["evidence_key"] is not None and self._evidence_problem(conn, row["tenant"], row["evidence_key"], current):
            return "evidence_changed"
        if row["response"] is None or hashlib.sha256(bytes(row["response"])).hexdigest() != row["response_sha256"]:
            return "integrity"
        if row["authorization_binding"] is not None or row["request_digest"].startswith("a3:"):
            if (not self._bound(conn, current, authority, row["authorization_binding"], row["request_digest"],
                                row["response_sha256"], row["decision_key"])
                    or attempt_id(row["decision_key"], row["attempt"]) != row["release_id"]):
                return "authority_withdrawn"
        if not authority_check():  # the dispatch decision, separate from the seal decision (row 3)
            return "authority_withdrawn"
        return None

    def _claim(self, conn, row) -> Claim:
        token = uuid.uuid4().hex
        conn.execute("UPDATE releases SET state = 'dispatching', attempts = attempts + 1, claim_token = ?, "
                     "claimed_at_us = ?, dispatch_policy_epoch = policy_epoch WHERE release_id = ?",
                     (token, self._now(), row["release_id"]))
        return Claim(row["release_id"], token, bytes(row["response"]))

    def claim(self, release_id: str, *, authority_check: Callable[[], bool],
              recipient: Principal | None = None) -> Claim | None:
        """Claim a sealed release for exactly one worker. Returns None if it was already dispatched.
        Raises ReleaseRefused('claimed') while another worker holds it, the void reason if it is voided,
        or (after durably voiding it) the reason it may no longer be sent."""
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
            if row["state"] == "dispatching":
                raise ReleaseRefused("claimed")
            reason = self._recheck(conn, row, authority_check)
            if reason is None:
                return self._claim(conn, row)
            self._void(conn, release_id, reason)
        raise ReleaseRefused(reason)

    def complete(self, claim: Claim) -> None:
        """Record that the claim holder sent the bytes. Idempotent for the holder; refused for anyone else."""
        with self.ledger._write() as conn:
            row = conn.execute("SELECT state, claim_token FROM releases WHERE release_id = ?",
                               (claim.release_id,)).fetchone()
            if row is None or row["claim_token"] != claim.token:
                raise ReleaseRefused("not_claimed")
            if row["state"] == "dispatched":
                return
            if row["state"] != "dispatching":
                raise ReleaseRefused("claim_lost")  # voided while the holder was sending (recovery, rotation)
            conn.execute("UPDATE releases SET state = 'dispatched', response = NULL, authorization_binding = NULL, finished_at_us = ? "
                         "WHERE release_id = ?", (self._now(), claim.release_id))

    def dispatch(self, release_id: str, send: Callable[[str, bytes], None], *,
                 authority_check: Callable[[], bool]) -> str:
        """claim -> send(release_id, bytes) -> complete. If ``send`` raises, the release stays
        'dispatching' (ambiguous) until ``recover`` discards it."""
        claim = self.claim(release_id, authority_check=authority_check)
        if claim is None:
            return "already_dispatched"
        send(release_id, claim.payload)
        self.complete(claim)
        return "dispatched"

    # ------------------------------------------------------------ recovery

    def pending(self) -> list[Release]:
        conn = self.ledger._connect()
        try:
            return [_release(r) for r in conn.execute(
                "SELECT * FROM releases WHERE state IN ('sealed', 'dispatching') ORDER BY sealed_at_us, release_id")]
        finally:
            conn.close()

    def _redeliver(self, release_id: str, send: Callable[[str, bytes], None], authority_check) -> str:
        with self.ledger._write() as conn:
            row = conn.execute("SELECT * FROM releases WHERE release_id = ?", (release_id,)).fetchone()
            if row["state"] != "dispatching":
                return "unchanged"
            if row["request_digest"].startswith("a3:") or row["authorization_binding"]:
                return "pending:recipient_required"
            reason = self._recheck(conn, row, authority_check)
            if reason is not None:
                self._void(conn, release_id, reason)
                raise ReleaseRefused(reason)
            claim = self._claim(conn, row)   # a new token: the dead holder can no longer complete
        send(release_id, claim.payload)
        self.complete(claim)
        return "dispatched"

    def recover(self, send: Callable[[str, bytes], None], *, authority_check_for: Callable[[Release], bool],
                redeliver: bool = False, min_claim_age_seconds: float = 0.0) -> dict[str, str]:
        """``authority_check_for(release)`` receives the release with its authority reconstructed from the
        durable record (``release.authority``) and must resolve it securely before saying yes.

        ``dispatching`` releases whose claim is at least ``min_claim_age_seconds`` old are voided
        (``ambiguous_after_crash``); younger claims are left to their holder (``claimed``). With the
        default 0 every claim counts as dead, which is right after a single-process restart.
        ``redeliver=True`` re-sends instead, and needs ``allow_redelivery=True`` on the store."""
        if redeliver and not self.allow_redelivery:
            raise ValueError("Redelivery is disabled; create the store with allow_redelivery=True only under a "
                             "separately approved receiver-deduplication protocol.")
        lease = int(min_claim_age_seconds * 1_000_000)
        outcome = {}
        for release in self.pending():
            check = (lambda r=release: authority_check_for(r))
            if release.state == "dispatching":
                if release.claimed_at_us is not None and self._now() - release.claimed_at_us < lease:
                    outcome[release.release_id] = "claimed"
                    continue
                if not redeliver:
                    with self.ledger._write() as conn:
                        changed = conn.execute(
                            "UPDATE releases SET state = 'voided', void_reason = 'ambiguous_after_crash', "
                            "response = NULL, authorization_binding = NULL, finished_at_us = ? WHERE release_id = ? AND state = 'dispatching' "
                            "AND claimed_at_us IS ?", (self._now(), release.release_id, release.claimed_at_us)
                        ).rowcount
                    outcome[release.release_id] = "voided:ambiguous_after_crash" if changed else "unchanged"
                    continue
                try:
                    outcome[release.release_id] = self._redeliver(release.release_id, send, check)
                except ReleaseRefused as refused:
                    outcome[release.release_id] = f"voided:{refused.reason}"
                continue
            try:
                outcome[release.release_id] = self.dispatch(release.release_id, send, authority_check=check)
            except ReleaseRefused as refused:
                if refused.reason in ("recipient_required", "claimed"):
                    outcome[release.release_id] = "pending:" + refused.reason
                else:
                    outcome[release.release_id] = f"voided:{refused.reason}"
        return outcome

    def get(self, release_id: str) -> Release | None:
        conn = self.ledger._connect()
        try:
            row = conn.execute("SELECT * FROM releases WHERE release_id = ?", (release_id,)).fetchone()
        finally:
            conn.close()
        return None if row is None else _release(row)


__all__ = ["Authority", "Claim", "PUBLIC_STATUS", "Release", "ReleaseRefused", "ReleaseStore", "VOID_REASONS",
           "acl_certification", "attempt_id", "release_id_for"]
