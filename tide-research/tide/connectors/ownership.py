"""Ownership adapters for SQL databases and generic REST/JSON services (``service_owners`` facts).

Both read rows ``(row id, service id, owner id, [valid_from, valid_to], updated marker)``:

* if the source states effective times (``valid_from`` column/field present), versions are EFFECTIVE
  over ``[valid_from, valid_to)``;
* otherwise they are OBSERVED at the row's update time. They are never promoted to effective time,
  so exact ``service_owners`` answers abstain on them (TIDE §6.1 "do not fabricate effective dates").

Incremental sync uses a monotone watermark column/field (``updated``), inclusive, so equal timestamps
are re-read and deduplicated by event id. Deletions are discovered by reconciliation (full listing).

A scope bound to ONE service (``partition`` other than ``*``) lists and feeds only that service's
rows: a row whose service changed is reported by the destination scope (move frontier), and
``locate`` re-reads a vanished row by id wherever it is now, so reconciliation tells a deletion
(no such row) from a move to another service. Both adapters read the owning system of record
directly, so a missing row is a deletion; for the REST adapter that is a requirement on the API
(404 must mean "no such row", not "not visible").
"""

import sqlite3
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone

from ..events import VersionDraft
from ..model import Ownership, SourceReference, TimeBasis
from .core import NormalizedFact, NotFound, Page, PermanentError, Transport, Undecodable, check


def _time(value) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, tz=timezone.utc)
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


@dataclass
class _OwnershipNormalizer:
    source_instance: str
    scope_id: str
    partition: str = "*"           # '*' (whole relation) or one service id
    history_since: datetime | None = None  # operator attestation only (see connectors.core)

    @property
    def partitions(self) -> tuple[tuple[str, str], ...]:
        return (("ownership", self.partition),)

    def relation_of(self, record_key: str) -> str:
        return "ownership"

    def fact_id(self, row_id) -> str:
        return f"{self.source_instance}:ownership:{row_id}"

    def _mine(self, item) -> bool:
        """Rows outside a single-service partition are another scope's (a move is reported there)."""
        if self.partition == "*" or not isinstance(item, NormalizedFact) or not item.drafts:
            return True
        return item.drafts[-1].fields.service_id == self.partition

    def locate(self, record_key: str, locator: str | None = None) -> NormalizedFact:
        """The row wherever it is now (NotFound: no such row, i.e. deleted at the source)."""
        return self.fetch(record_key)[0]

    def normalize(self, row: Mapping) -> NormalizedFact | Undecodable:
        key = None
        try:
            key = self.fact_id(row["id"])
            if row.get("service_id") in (None, "") or row.get("owner_id") in (None, "") or row.get("updated") is None:
                raise ValueError("service_id, owner_id and the update marker are required")
            service, owner, updated = str(row["service_id"]), str(row["owner_id"]), str(row["updated"])
            valid_from = _time(row.get("valid_from"))
            if valid_from is not None:
                start, end, basis = valid_from, _time(row.get("valid_to")), TimeBasis.EFFECTIVE
            else:
                start, end, basis = _time(updated), None, TimeBasis.OBSERVED
            if start is None:
                raise ValueError("row has neither valid_from nor an update time")
            version = f"{updated}|{start.isoformat()}|{end.isoformat() if end else ''}"
            resource = f"{self.source_instance}:service:{service}"
            draft = VersionDraft(version, Ownership(service, owner), start, end, resource,
                                 SourceReference(key, version, resource), basis)
            return NormalizedFact(key, "ownership", (draft,), updated)
        except (KeyError, TypeError, ValueError) as error:
            return Undecodable(key, "ownership" if key else None, f"{type(error).__name__}: {error}", dict(row))


@dataclass
class SqlOwnershipAdapter(_OwnershipNormalizer):
    """``connect`` returns a DB-API connection; ``table`` and column names are fixed at configuration
    time (identifiers are validated, values are always bound parameters)."""

    connect: Callable[[], sqlite3.Connection] = None
    table: str = "service_owners"
    columns: Mapping[str, str] = field(default_factory=lambda: {
        "id": "id", "service_id": "service_id", "owner_id": "owner_id", "valid_from": "valid_from",
        "valid_to": "valid_to", "updated": "updated_at"})
    page_size: int = 500

    def __post_init__(self) -> None:
        for name in (self.table, *self.columns.values()):
            if not name.replace("_", "").isalnum():
                raise ValueError(f"Unsafe SQL identifier {name!r}.")

    def _select(self, where: str = "", params: tuple = (), order: str = "") -> list[dict]:
        cols = ", ".join(f"{column} AS {alias}" for alias, column in self.columns.items())
        conn = self.connect()
        try:
            cursor = conn.execute(f"SELECT {cols} FROM {self.table} {where} {order}", params)
            names = [d[0] for d in cursor.description]
            return [dict(zip(names, row)) for row in cursor.fetchall()]
        finally:
            conn.close()

    def changes(self, cursor: str | None) -> Page:
        """Cursor = '<updated>|<last id>' keyset pagination over (updated, id), inclusive on updated."""
        since, last_id = (cursor.split("|", 1) if cursor else ("", ""))
        updated, row_id = self.columns["updated"], self.columns["id"]
        rows = self._select(f"WHERE {updated} > ? OR ({updated} = ? AND CAST({row_id} AS TEXT) > ?)",
                            (since, since, last_id), f"ORDER BY {updated}, CAST({row_id} AS TEXT) LIMIT {self.page_size}")
        items = tuple(item for item in (self.normalize(row) for row in rows) if self._mine(item))
        if not rows:
            return Page((), cursor, False)
        last = rows[-1]
        return Page(items, f"{last['updated']}|{last['id']}", len(rows) == self.page_size)

    def listing(self) -> Iterator[NormalizedFact | Undecodable]:
        for row in self._select(order=f"ORDER BY {self.columns['id']}"):
            item = self.normalize(row)
            if self._mine(item):
                yield item

    def fetch(self, record_key: str) -> list[NormalizedFact]:
        row_id = record_key.rsplit(":", 1)[-1]
        rows = self._select(f"WHERE CAST({self.columns['id']} AS TEXT) = ?", (row_id,))
        if not rows:
            raise NotFound(record_key)
        fact = self.normalize(rows[0])
        if isinstance(fact, Undecodable):
            raise PermanentError(fact.error)
        return [fact]


@dataclass
class RestOwnershipAdapter(_OwnershipNormalizer):
    """Generic JSON API: ``GET {base_url}{path}?updated_since=..&page_token=..`` returning
    ``{"items": [...], "next_page_token": str | null}``; field names are mapped by ``fields``."""

    transport: Transport = None
    base_url: str = "https://ownership.example.internal"
    path: str = "/v1/ownerships"
    headers: Mapping[str, str] = field(default_factory=dict)
    fields: Mapping[str, str] = field(default_factory=lambda: {
        "id": "id", "service_id": "service", "owner_id": "owner", "valid_from": "effective_from",
        "valid_to": "effective_to", "updated": "updated_at"})

    def _map(self, item: Mapping) -> dict:
        return {alias: item.get(name) for alias, name in self.fields.items()}

    def _page(self, params: Mapping[str, str]) -> dict:
        body = check(self.transport("GET", f"{self.base_url}{self.path}", dict(self.headers), dict(params))).body
        if not isinstance(body, dict) or not isinstance(body.get("items"), list):
            raise PermanentError("Unexpected ownership API response shape.")
        return body

    def changes(self, cursor: str | None) -> Page:
        """Cursor = '<updated_since>|<page token>'."""
        since, token = (cursor.split("|", 1) if cursor else ("", ""))
        params = {"updated_since": since, **({"page_token": token} if token else {})}
        body = self._page(params)
        rows = [self._map(item) for item in body["items"]]
        items = tuple(item for item in (self.normalize(row) for row in rows) if self._mine(item))
        if body.get("next_page_token"):
            return Page(items, f"{since}|{body['next_page_token']}", True)
        newest = max([since] + [str(r["updated"]) for r in rows if r.get("updated") is not None])
        return Page(items, f"{newest}|", False)

    def listing(self) -> Iterator[NormalizedFact | Undecodable]:
        token = ""
        while True:
            body = self._page({"page_token": token} if token else {})
            for item in body["items"]:
                normalized = self.normalize(self._map(item))
                if self._mine(normalized):
                    yield normalized
            token = body.get("next_page_token") or ""
            if not token:
                return

    def fetch(self, record_key: str) -> list[NormalizedFact]:
        row_id = record_key.rsplit(":", 1)[-1]
        body = check(self.transport("GET", f"{self.base_url}{self.path}/{row_id}", dict(self.headers), {})).body
        fact = self.normalize(self._map(body))
        if isinstance(fact, Undecodable):
            raise PermanentError(fact.error)
        return [fact]
