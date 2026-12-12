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
"""

import hashlib
import hmac
import json
import random
import time
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Protocol

from ..events import ChangeEvent, VersionDraft
from ..maintenance import Maintenance
from ..store import LedgerIntegrityError
from ..store_codec import canonical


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

    def _apply(self, fact: NormalizedFact) -> bool:
        eid = event_id(self.adapter.source_instance, fact)
        if self.m.event_applied(self.tenant, eid):
            return False
        self.m.apply(ChangeEvent(self.tenant, eid, self.adapter.source_instance, self.adapter.scope_id,
                                 self._next_sequence(), "upsert" if fact.drafts else "delete", fact.fact_id,
                                 fact.relation, self.clock(), fact.drafts))
        return True

    def _unknown(self, fact_id: str, relation: str, why: str) -> None:
        stamp = self.clock().strftime("%Y%m%dT%H%M%S%f")
        self.m.apply(ChangeEvent(self.tenant, f"{self.adapter.source_instance}:{fact_id}:unknown:{stamp}:{why}",
                                 self.adapter.source_instance, self.adapter.scope_id, self._next_sequence(),
                                 "unknown_change", fact_id, relation, self.clock()))

    # -- incremental sync
    def sync_incremental(self, *, max_pages: int = 1000) -> SyncReport:
        self.ensure_registered()
        cursor = self.cursor()
        applied = skipped = dead = pages = 0
        for _ in range(max_pages):
            page = self.retry.call(lambda: self.adapter.changes(cursor))
            pages += 1
            for item in page.items:
                if isinstance(item, Undecodable):
                    self._dead_letter(item)
                    dead += 1
                elif self._apply(item):
                    applied += 1
                else:
                    skipped += 1
            if page.next_cursor is not None:
                cursor = page.next_cursor
                self._save_cursor(cursor)
            if not page.has_more:
                break
        return SyncReport(applied, skipped, dead, pages, cursor, "ok")

    # -- reconciliation (the only path that certifies)
    def reconcile(self, reconciliation_id: str | None = None) -> SyncReport:
        self.ensure_registered()
        through = self._status()["last_sequence"]
        snapshot: dict[str, tuple[VersionDraft, ...]] = {}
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
        rid = reconciliation_id or hashlib.sha256(canonical({
            "through": through, "facts": {k: [d.digest() for d in v] for k, v in sorted(snapshot.items())},
            "at": self.clock().isoformat()}).encode("utf-8")).hexdigest()[:24]
        result = self.m.reconcile(self.tenant, self.adapter.source_instance, self.adapter.scope_id,
                                  through_sequence=through, snapshot=snapshot, reconciliation_id=rid)
        return SyncReport(applied=result.get("changed_facts", 0), status=result["status"])

    # -- authoritative refresh (webhooks)
    def refresh(self, record_key: str) -> SyncReport:
        """``record_key`` is a fact id, optionally followed by '#<source locator>' (e.g. an issue number)."""
        self.ensure_registered()
        fact_key = record_key.split("#", 1)[0]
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
                applied += self._apply(fact)
            except LedgerIntegrityError:
                # e.g. a deletion of a fact this scope never held: nothing to delete here
                if fact.drafts:
                    raise
        return SyncReport(applied=applied)

    # -- permissions (deletion and permission tracking)
    def sync_permissions(self, denied_resources: Iterable[str]) -> dict | None:
        """Persist the source's current deny set as a policy transition when it changed."""
        body = sorted(set(denied_resources))
        digest = hashlib.sha256(canonical(body).encode("utf-8")).hexdigest()
        if self.cursor("acl") == digest:
            return None
        result = self.m.apply_policy_change(self.tenant, f"{self.adapter.source_instance}:acl:{digest[:24]}",
                                            {"source": self.adapter.source_instance, "deny": body})
        self._save_cursor(digest, "acl")
        return result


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
