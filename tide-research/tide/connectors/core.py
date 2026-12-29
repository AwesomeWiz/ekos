"""Connector sync framework: incremental sync, reconciliation, retry/backoff, dead letters, webhooks.

Correctness rules (synchronization consistency before performance):

* A connector never certifies anything by itself. Only ``reconcile`` (a complete, successful listing
  of the scope) marks a scope complete. Incremental feeds keep it complete only while sequences stay
  contiguous; anything doubtful decertifies it.
* Each change is applied as the complete current belief about one fact (all its version drafts).
  Feeds may overlap (cursor granularity, retries): duplicates are skipped by event id, and an event
  id is derived from the fact, the source's update marker and the content, so A -> B -> A is three
  distinct events while a re-fetch of the same state is one.
* A record that cannot be normalized is dead-lettered AND decertifies the scope (``unknown_change``
  for an identified fact, a scope gap otherwise). Silently dropping it could make a wrong answer exact.
* Webhooks are hints, not state: after signature verification and delivery dedupe, the runner
  re-fetches the record from the source (authoritative). A failed re-fetch is an ``unknown_change``.
* Cursors are saved after their page is applied (at-least-once). Losing a cursor costs re-fetching,
  never correctness.
* Transports are injected (``Transport``); no network library is imported here.
* Observation order (migration 0008). Every source read takes a ledger ticket BEFORE it starts, and
  each applied record is stamped with it. A delivery read under an older ticket than the state the
  ledger already holds is never applied over it, and a deletion leaves a tombstone, so concurrent
  refreshes, overlapping pages and slow listings cannot reorder a record's history.
* History is never inferred from a current-state response. Reconciliation certifies only from the
  start of the scope's current continuous observation period (the read start of the first complete
  listing after the scope was last uncertified), unless the adapter attests ``history_since``.
* Freshness: a feed pass that reaches its end on a complete scope records the source time through
  which the scope is known complete (its read start); ``ReadView.certify_fresh`` checks it.
* Vanished records are classified, never guessed: deleted (the source says so), moved out (the
  source shows where), or unclassified, which leaves the scope uncertified until the source answers
  or an operator records an explicit resolution (``resolve_vanished``).
"""

import hashlib
import hmac
import json
import random
import time
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from typing import Protocol

from ..dependencies import partition_matches
from ..events import ChangeEvent, VersionDraft
from ..maintenance import Maintenance
from ..store import IdempotencyConflict, LedgerIntegrityError
from ..store_codec import canonical, encode_fields, from_us, to_us


# ---------------------------------------------------------------- errors and transport

class ConnectorError(Exception):
    pass


class TransientError(ConnectorError):
    """Retry with backoff (timeouts, 5xx, connection resets)."""


class RateLimited(TransientError):
    def __init__(self, message: str, retry_after: float | None = None):
        super().__init__(message)
        self.retry_after = retry_after


class PermanentError(ConnectorError):
    """Do not retry (4xx other than 404/429, schema violations)."""


class NotFound(ConnectorError):
    """The record does not exist at the source (deleted or never existed)."""


class Unclassified(ConnectorError):
    """The source cannot say whether a vanished record was deleted or moved (e.g. HTTP 404 where the
    provider documents 404 for both). Reconciliation does not certify the scope."""


class TransferredOut(ConnectorError):
    """The record now lives outside this scope, but the source does not supply a verified identity and
    history across the move. Reconciliation does not certify the scope."""


class Unlocatable(ConnectorError):
    """The adapter has no way to re-fetch this record kind. Only raised for records in whole-relation
    partitions, where a record cannot move to another partition: the listing is authoritative."""


class BindingMismatch(PermanentError):
    """The configured source alias now resolves to a different native resource (e.g. a repository
    deleted and recreated under the same name). Nothing may be read through the binding."""


@dataclass(frozen=True, slots=True)
class Response:
    status: int
    body: object
    headers: Mapping[str, str] = field(default_factory=dict)


Transport = Callable[[str, str, Mapping[str, str], Mapping[str, str]], Response]  # (method, url, headers, params)


def check(response: Response) -> Response:
    """Map HTTP status to the error taxonomy."""
    status = response.status
    if 200 <= status < 300:
        return response
    if status == 404:
        raise NotFound(f"HTTP 404")
    if status == 429 or (status == 403 and str(response.headers.get("x-ratelimit-remaining", "")) == "0"):
        after = response.headers.get("retry-after")
        raise RateLimited(f"HTTP {status}", float(after) if after else None)
    if status >= 500 or status == 408:
        raise TransientError(f"HTTP {status}")
    raise PermanentError(f"HTTP {status}")


@dataclass
class RetryPolicy:
    """Exponential backoff with full jitter; honours Retry-After. ``sleep`` and ``rng`` are injectable."""

    max_attempts: int = 5
    base_delay: float = 0.5
    max_delay: float = 30.0
    sleep: Callable[[float], None] = time.sleep
    rng: random.Random = field(default_factory=random.Random)

    def call(self, fn: Callable[[], object]):
        for attempt in range(1, self.max_attempts + 1):
            try:
                return fn()
            except TransientError as error:
                if attempt == self.max_attempts:
                    raise
                if isinstance(error, RateLimited) and error.retry_after is not None:
                    delay = min(self.max_delay, error.retry_after)
                else:
                    delay = self.rng.uniform(0, min(self.max_delay, self.base_delay * 2 ** (attempt - 1)))
                self.sleep(delay)
        raise AssertionError("unreachable")


# ---------------------------------------------------------------- adapter contract

@dataclass(frozen=True, slots=True)
class NormalizedFact:
    """The complete current belief about one fact: every version draft that should be open."""

    fact_id: str
    relation: str
    drafts: tuple[VersionDraft, ...]   # empty: the fact no longer exists
    update_marker: str                 # the source's own change marker (updated_at, etag, history id)
    locator: str | None = None         # how to re-fetch the record later (e.g. a GitHub issue number)


@dataclass(frozen=True, slots=True)
class Undecodable:
    """A source record the adapter could not normalize."""

    record_key: str | None             # a fact id when identifiable
    relation: str | None
    error: str
    payload: object


@dataclass(frozen=True, slots=True)
class Page:
    items: tuple[NormalizedFact | Undecodable, ...]
    next_cursor: str | None            # cursor to resume AFTER this page
    has_more: bool


class SourceAdapter(Protocol):
    source_instance: str
    scope_id: str
    partitions: tuple[tuple[str, str], ...]

    def changes(self, cursor: str | None) -> Page: ...            # incremental feed, oldest change first
    def listing(self) -> Iterator[NormalizedFact | Undecodable]: ...  # complete listing of the scope
    def fetch(self, record_key: str) -> list[NormalizedFact]: ...  # authoritative re-fetch (raises NotFound)
    def relation_of(self, record_key: str) -> str: ...
    # Optional:
    #   locate(fact_id, locator=None) -> NormalizedFact
    #                                       the fact's complete current history WHEREVER it lives now.
    #                                       Raises NotFound when the source says it was deleted,
    #                                       Unclassified / TransferredOut when it cannot say, and
    #                                       Unlocatable for whole-relation record kinds it cannot fetch.
    #   history_since: datetime | None      ATTESTATION that listing() carries complete history from this
    #                                       valid time. None (default): certificates start at the scope's
    #                                       continuous observation period, never earlier.


# ---------------------------------------------------------------- runner

@dataclass(frozen=True, slots=True)
class SyncReport:
    applied: int = 0
    skipped: int = 0
    dead_lettered: int = 0
    pages: int = 0
    cursor: str | None = None
    status: str = "ok"


def event_id(source_instance: str, fact: NormalizedFact) -> str:
    digest = hashlib.sha256(canonical([d.digest() for d in fact.drafts]).encode("utf-8")).hexdigest()[:16]
    return f"{source_instance}:{fact.fact_id}:{fact.update_marker}:{digest}"


def truncate(drafts: tuple[VersionDraft, ...], at: datetime) -> tuple[VersionDraft, ...]:
    """The part of a history before ``at``: versions starting at or after it are dropped, and a version
    spanning it is closed at ``at`` under a new version id (a stored version never changes, L1)."""
    out = []
    for draft in drafts:
        if draft.valid_from >= at:
            continue
        if draft.valid_to is None or draft.valid_to > at:
            draft = replace(draft, version=f"{draft.version}~until-{to_us(at)}", valid_to=at)
        out.append(draft)
    return tuple(out)


class SyncRunner:
    def __init__(self, maintenance: Maintenance, adapter: SourceAdapter, tenant: str, *,
                 retry: RetryPolicy | None = None, clock: Callable[[], datetime] | None = None):
        self.m, self.adapter, self.tenant = maintenance, adapter, tenant
        self.retry = retry or RetryPolicy()
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    # -- registration and state
    def ensure_registered(self) -> None:
        try:
            self.m.scope_status(self.tenant, self.adapter.source_instance, self.adapter.scope_id)
        except LedgerIntegrityError:
            self.m.register_scope(self.tenant, self.adapter.source_instance, self.adapter.scope_id,
                                  self.adapter.partitions)

    def _status(self) -> dict:
        return self.m.scope_status(self.tenant, self.adapter.source_instance, self.adapter.scope_id)

    def cursor(self, name: str = "changes") -> str | None:
        conn = self.m.ledger._connect()
        try:
            row = conn.execute("SELECT value FROM connector_cursors WHERE tenant = ? AND source_instance = ? "
                               "AND scope_id = ? AND name = ?",
                               (self.tenant, self.adapter.source_instance, self.adapter.scope_id, name)).fetchone()
            return None if row is None else row[0]
        finally:
            conn.close()

    def _save_cursor(self, value: str, name: str = "changes") -> None:
        with self.m.ledger._write() as conn:
            epoch = conn.execute("SELECT COALESCE(MAX(epoch), 0) FROM commits").fetchone()[0]
            conn.execute("INSERT INTO connector_cursors VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT "
                         "(tenant, source_instance, scope_id, name) DO UPDATE SET value = excluded.value, "
                         "updated_epoch = excluded.updated_epoch",
                         (self.tenant, self.adapter.source_instance, self.adapter.scope_id, name, value, epoch))

    def dead_letters(self) -> list[dict]:
        conn = self.m.ledger._connect()
        try:
            return [dict(r) for r in conn.execute(
                "SELECT * FROM connector_dead_letters WHERE tenant = ? AND source_instance = ? AND scope_id = ? "
                "ORDER BY dead_letter_id", (self.tenant, self.adapter.source_instance, self.adapter.scope_id))]
        finally:
            conn.close()

    def _dead_letter(self, item: Undecodable) -> None:
        with self.m.ledger._write() as conn:
            epoch = conn.execute("SELECT COALESCE(MAX(epoch), 0) FROM commits").fetchone()[0]
            try:
                payload = canonical(item.payload)
            except TypeError:
                payload = json.dumps(repr(item.payload))
            conn.execute("INSERT INTO connector_dead_letters (tenant, source_instance, scope_id, record_key, error, "
                         "payload, recorded_epoch) VALUES (?, ?, ?, ?, ?, ?, ?)",
                         (self.tenant, self.adapter.source_instance, self.adapter.scope_id, item.record_key,
                          item.error[:500], payload, epoch))
        if item.record_key is not None and item.relation is not None:
            self._unknown(item.record_key, item.relation, f"undecodable:{item.error[:40]}")
        else:
            self.m.mark_gap(self.tenant, self.adapter.source_instance, self.adapter.scope_id, "undecodable record")

    # -- applying
    def _next_sequence(self) -> int:
        return self._status()["last_sequence"] + 1

    def _ticket(self, purpose: str) -> tuple[int, datetime]:
        """Take an observation ticket BEFORE reading the source; returns it with the read start time."""
        at = self.clock()
        return self.m.observation_ticket(self.tenant, self.adapter.source_instance, self.adapter.scope_id,
                                         purpose, at), at

    def _apply(self, fact: NormalizedFact, ticket: int | None = None) -> bool:
        eid = event_id(self.adapter.source_instance, fact)
        if self.m.event_applied(self.tenant, eid):
            return False
        metadata = {k: v for k, v in (("observation", ticket), ("locator", fact.locator)) if v is not None}
        event = ChangeEvent(self.tenant, eid, self.adapter.source_instance, self.adapter.scope_id,
                            self._next_sequence(), "upsert" if fact.drafts else "delete", fact.fact_id,
                            fact.relation, self.clock(), fact.drafts, metadata=metadata)
        if not fact.drafts:
            return self.m.apply(event).disposition != "stale_not_applied"  # callers decide about foreign deletes
        # An upsert the ledger cannot accept is recorded and decertifies the scope (never lost).
        receipt = self.m.submit(event)
        return receipt.status != "rejected" and receipt.disposition != "stale_not_applied"

    def _unknown(self, fact_id: str, relation: str, why: str) -> None:
        stamp = self.clock().strftime("%Y%m%dT%H%M%S%f")
        self.m.apply(ChangeEvent(self.tenant, f"{self.adapter.source_instance}:{fact_id}:unknown:{stamp}:{why}",
                                 self.adapter.source_instance, self.adapter.scope_id, self._next_sequence(),
                                 "unknown_change", fact_id, relation, self.clock()))

    # -- incremental sync
    def sync_incremental(self, *, max_pages: int = 1000) -> SyncReport:
        """Apply the feed from the saved cursor. A pass that reaches the end of the feed records the
        scope's freshness (its read start) when the scope is complete."""
        self.ensure_registered()
        cursor = self.cursor()
        applied = skipped = dead = pages = 0
        started, finished = None, False
        for _ in range(max_pages):
            ticket, at = self._ticket("changes")
            started = started or at
            try:
                page = self.retry.call(lambda: self.adapter.changes(cursor))
            except BindingMismatch as error:
                self.m.mark_gap(self.tenant, self.adapter.source_instance, self.adapter.scope_id,
                                f"binding mismatch: {error}"[:200])
                return SyncReport(applied, skipped, dead, pages, cursor, "binding_mismatch")
            pages += 1
            for item in page.items:
                if isinstance(item, Undecodable):
                    self._dead_letter(item)
                    dead += 1
                elif self._apply(item, ticket):
                    applied += 1
                else:
                    skipped += 1
            if page.next_cursor is not None:
                cursor = page.next_cursor
                self._save_cursor(cursor)
            if not page.has_more:
                finished = True
                break
        if finished and started is not None:
            self.m.record_freshness(self.tenant, self.adapter.source_instance, self.adapter.scope_id, started)
        return SyncReport(applied, skipped, dead, pages, cursor, "ok")

    # -- explicit resolution of vanished records (operator decision, durable)
    def resolve_vanished(self, fact_id: str, disposition: str, *, departed_at: datetime | None = None,
                         note: str = "") -> None:
        """Record an operator's resolution for a vanished record the source could not classify.

        ``deleted``: reconciliation deletes it. ``departed``: it left this scope at ``departed_at``; the
        history the ledger holds is kept up to that instant and nothing is asserted after it. The
        resolution is durable (connector state) and applied by every later reconciliation."""
        if disposition not in ("deleted", "departed"):
            raise ValueError("A vanished record is resolved as deleted or departed.")
        if (disposition == "departed") != (departed_at is not None):
            raise ValueError("departed needs departed_at, and only departed takes it.")
        self._save_cursor(canonical({"disposition": disposition, "departed_at": to_us(departed_at),
                                     "note": note[:200]}), name=f"vanished:{fact_id}")

    def vanished_resolution(self, fact_id: str) -> dict | None:
        value = self.cursor(name=f"vanished:{fact_id}")
        return None if value is None else json.loads(value)

    # -- reconciliation (the only path that certifies)
    def reconcile(self, reconciliation_id: str | None = None) -> SyncReport:
        self.ensure_registered()
        through = self._status()["last_sequence"]
        snapshot: dict[str, tuple[VersionDraft, ...]] = {}
        locators: dict[str, str] = {}
        ticket, read_start = self._ticket("listing")
        try:
            items = self.retry.call(lambda: list(self.adapter.listing()))
        except ConnectorError as error:
            self.m.mark_gap(self.tenant, self.adapter.source_instance, self.adapter.scope_id,
                            f"listing failed: {type(error).__name__}")
            return SyncReport(status="listing_failed")
        bad = [item for item in items if isinstance(item, Undecodable)]
        for item in bad:
            self._dead_letter(item)
        if bad:  # an incomplete listing must not certify, and must not delete what it failed to read
            return SyncReport(dead_lettered=len(bad), status="not_certified")
        for item in items:
            if item.drafts:
                if item.fact_id in snapshot:
                    raise PermanentError(f"Listing returned fact {item.fact_id} twice.")
                snapshot[item.fact_id] = item.drafts
                if item.locator is not None:
                    locators[item.fact_id] = item.locator
        moved_out: dict[str, tuple[VersionDraft, ...]] = {}
        locate = getattr(self.adapter, "locate", None)
        for fact_id in sorted(self._held() - set(snapshot)):
            stored = self.m.source_observation(self.tenant, self.adapter.source_instance, fact_id)
            if stored is not None and stored["observation"] > ticket:
                continue                          # observed after the listing started: preserved as is
            resolution = self.vanished_resolution(fact_id)
            if resolution is not None:            # an explicit operator decision, applied every time
                if resolution["disposition"] == "departed":
                    kept = truncate(self.m.open_drafts(self.tenant, fact_id), from_us(resolution["departed_at"]))
                    if kept:
                        snapshot[fact_id] = kept
                continue
            if locate is None:
                continue                          # adapter contract without locate: absence is deletion
            # Missed-move detection: a fact the ledger holds here but the listing lacks was either
            # deleted or moved to a scope whose feed has not reported it. Ask the source which.
            locator = None if stored is None else stored["locator"]
            try:
                found = self.retry.call(lambda f=fact_id, loc=locator: locate(f, locator=loc))
            except (NotFound, Unlocatable):
                continue                          # deleted at the source (or listing authoritative): delete
            except ConnectorError as error:
                self.m.mark_gap(self.tenant, self.adapter.source_instance, self.adapter.scope_id,
                                f"vanished fact unclassified: {type(error).__name__}: {fact_id}"[:200])
                return SyncReport(status="not_certified")
            if found.drafts and not self._inside(found.drafts):
                moved_out[fact_id] = found.drafts
            else:                                 # the listing and the record disagree: do not certify
                self.m.mark_gap(self.tenant, self.adapter.source_instance, self.adapter.scope_id,
                                "listing omitted a fact the source still places here")
                return SyncReport(status="not_certified")
        rid = reconciliation_id or hashlib.sha256(canonical({
            "through": through, "facts": {k: [d.digest() for d in v] for k, v in sorted(snapshot.items())},
            "at": self.clock().isoformat(), "ticket": ticket}).encode("utf-8")).hexdigest()[:24]
        try:
            result = self.m.reconcile(self.tenant, self.adapter.source_instance, self.adapter.scope_id,
                                      through_sequence=through, snapshot=snapshot, reconciliation_id=rid,
                                      valid_from=getattr(self.adapter, "history_since", None), moved_out=moved_out,
                                      observation=ticket, observed_from=read_start, locators=locators)
        except (LedgerIntegrityError, IdempotencyConflict) as error:
            # The source's snapshot cannot be applied (e.g. it rewrote a stored version under the same id).
            # Nothing of it was written; the scope must not stay certified on the older state.
            self.m.mark_gap(self.tenant, self.adapter.source_instance, self.adapter.scope_id,
                            f"reconciliation rejected: {type(error).__name__}: {error}"[:200])
            return SyncReport(status="rejected")
        return SyncReport(applied=result.get("changed_facts", 0), status=result["status"])

    def _held(self) -> set[str]:
        """Fact ids whose current version the ledger stores in this scope's partitions."""
        partitions = tuple(self.adapter.partitions)
        conn = self.m.ledger._connect()
        try:
            by_fact: dict[str, list] = {}
            for row in conn.execute("SELECT fact_id, version, relation, k1, k2, valid_from, valid_to FROM fact_versions "
                                    "WHERE tenant = ? AND tx_to IS NULL", (self.tenant,)):
                by_fact.setdefault(row["fact_id"], []).append(row)
            # C-02: facts another source instance published are never this scope's, whatever their keys.
            others = {r[0] for r in conn.execute("SELECT fact_id FROM fact_owners WHERE tenant = ? AND "
                                                 "source_instance <> ?", (self.tenant, self.adapter.source_instance))}
            # 0010: facts asserted only by other scopes (a sibling repository sharing '*') are not held here.
            mine = (self.adapter.source_instance, self.adapter.scope_id)
            asserted: dict[str, set] = {}
            for r in conn.execute("SELECT fact_id, source_instance, scope_id FROM fact_assertions WHERE tenant = ?",
                                  (self.tenant,)):
                asserted.setdefault(r[0], set()).add((r[1], r[2]))
            others |= {f for f, scopes in asserted.items() if mine not in scopes}
        finally:
            conn.close()
        held = set()
        for fact_id, rows in by_fact.items():
            if fact_id in others:
                continue
            row = Maintenance._current(rows)
            if any(relation == row["relation"] and partition_matches(relation, row["k1"], row["k2"], key)
                   for relation, key in partitions):
                held.add(fact_id)
        return held

    def _inside(self, drafts: tuple[VersionDraft, ...]) -> bool:
        current = max(drafts, key=lambda d: (d.valid_to is None, d.valid_from, d.version))
        encoded = encode_fields(current.fields)
        return any(relation == encoded.relation and partition_matches(relation, encoded.k1, encoded.k2, key)
                   for relation, key in self.adapter.partitions)

    # -- authoritative refresh (webhooks)
    def refresh(self, record_key: str) -> SyncReport:
        """``record_key`` is a fact id, optionally followed by '#<source locator>' (e.g. an issue number)."""
        self.ensure_registered()
        fact_key = record_key.split("#", 1)[0]
        ticket, _ = self._ticket("refresh")
        try:
            facts = self.retry.call(lambda: self.adapter.fetch(record_key))
        except NotFound:
            facts = [NormalizedFact(fact_key, self.adapter.relation_of(record_key), (), "deleted")]
        except ConnectorError as error:
            self._unknown(fact_key, self.adapter.relation_of(record_key), f"refetch:{type(error).__name__}")
            return SyncReport(status="unknown_change")
        applied = 0
        for fact in facts:
            try:
                applied += self._apply(fact, ticket)
            except LedgerIntegrityError:
                # e.g. a deletion of a fact this scope never held: nothing to delete here
                if fact.drafts:
                    raise
        return SyncReport(applied=applied)

    # -- permissions (deletion and permission tracking)
    def sync_permissions(self, denied_resources: Iterable[str], *, expected=None, event_id=None) -> dict | None:
        """Publish a complete observation; asynchronous sources must bind a pre-fetch fence."""
        return self.m.publish_permission_snapshot(
            self.tenant, self.adapter.source_instance, self.adapter.scope_id, denied_resources,
            expected=expected, event_id=event_id)

    def refresh_permissions(self, fetch_denied: Callable[[], Iterable[str]], *, event_id: str | None = None,
                            attempts: int = 2) -> dict | None:
        """Fence first, then fetch, then publish bound to that fence.

        The ledger fence is captured BEFORE the source ACL is read, so an observation fetched while
        another publisher advanced the policy epoch is refused (``LedgerIntegrityError``) instead of
        overwriting newer authority with older data. A refused observation is fetched again under a
        new fence, at most ``attempts`` times in total.
        """
        for attempt in range(1, attempts + 1):
            pin = self.m.fence(self.tenant)
            denied = self.retry.call(fetch_denied)
            try:
                return self.m.publish_permission_snapshot(
                    self.tenant, self.adapter.source_instance, self.adapter.scope_id, denied,
                    expected=pin, event_id=event_id)
            except LedgerIntegrityError:
                if attempt == attempts:
                    raise
        raise AssertionError("unreachable")


# ---------------------------------------------------------------- webhooks

def verify_hmac_sha256(secret: bytes, body: bytes, signature: str | None, *, prefix: str = "sha256=") -> bool:
    """Constant-time check of ``prefix + hex(HMAC-SHA256(secret, body))`` (GitHub and Jira webhook style)."""
    if not secret or signature is None or not signature.startswith(prefix):
        return False
    expected = hmac.new(secret, body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature[len(prefix):])


@dataclass(frozen=True, slots=True)
class WebhookOutcome:
    status: int        # HTTP status to return to the sender
    outcome: str


class WebhookReceiver:
    """Verify, dedupe, then refresh the referenced record from the source.

    ``extract`` maps a verified JSON payload to the record keys it touches (adapter specific).
    """

    def __init__(self, runner: SyncRunner, secret: bytes, extract: Callable[[dict], list[str]], *,
                 signature_header: str = "x-hub-signature-256", delivery_header: str = "x-github-delivery"):
        self.runner, self.secret, self.extract = runner, secret, extract
        self.signature_header, self.delivery_header = signature_header, delivery_header

    def handle(self, headers: Mapping[str, str], body: bytes) -> WebhookOutcome:
        headers = {k.lower(): v for k, v in headers.items()}
        if not verify_hmac_sha256(self.secret, body, headers.get(self.signature_header)):
            return WebhookOutcome(401, "bad_signature")
        delivery = headers.get(self.delivery_header)
        if not delivery:
            return WebhookOutcome(400, "missing_delivery_id")
        try:
            payload = json.loads(body)
        except ValueError:
            return WebhookOutcome(400, "bad_json")
        m, tenant, instance = self.runner.m, self.runner.tenant, self.runner.adapter.source_instance
        conn = m.ledger._connect()
        try:
            seen = conn.execute("SELECT outcome FROM webhook_deliveries WHERE tenant = ? AND source_instance = ? "
                                "AND delivery_id = ?", (tenant, instance, delivery)).fetchone()
        finally:
            conn.close()
        if seen is not None:
            return WebhookOutcome(200, "duplicate")
        try:
            keys = self.extract(payload)
        except (KeyError, TypeError, ValueError):
            m.mark_gap(tenant, instance, self.runner.adapter.scope_id, "unparseable webhook")
            keys, outcome = [], "gap"
        else:
            outcome = "refreshed"
        for key in keys:
            report = self.runner.refresh(key)
            if report.status != "ok":
                outcome = report.status
        with m.ledger._write() as w:  # recorded after processing: a crash before this is re-processed safely
            epoch = w.execute("SELECT COALESCE(MAX(epoch), 0) FROM commits").fetchone()[0]
            w.execute("INSERT INTO webhook_deliveries VALUES (?, ?, ?, ?, ?) ON CONFLICT DO NOTHING",
                      (tenant, instance, delivery, epoch, outcome))
        return WebhookOutcome(202, outcome)
