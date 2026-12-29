"""SQLite research ledger and certified snapshot readers (proposal r1; contracts C-02 to C-05).

Ledger invariants (each has a test in ``tests/test_ledger_store.py``):

L1  Append-only history. A stored version never changes except that ``tx_to`` is closed once,
    by a later commit. Re-delivering an identical version is a no-op; a different payload under
    an existing key is rejected.
L2  One effective version per logical fact at any bitemporal point (C-02). A write that would
    create overlapping effective versions of one ``fact_id`` is rejected as a whole.
L3  Atomic units. Versions, closures, coverage, mappings, heads and the commit record of one unit
    commit together or not at all.
L4  Strictly increasing global commit epochs; a unit can only commit above the current head.
    Units are idempotent by ``unit_id`` (same payload: original epoch; different payload: rejected).
L5  Snapshot reads. Every reader call uses one read transaction: facts, coverage, mapping, head and
    snapshot identity come from the same committed view, even while writers commit.
L6  Coverage is never inferred from returned facts. It is read from explicit, transaction-time
    versioned certificates; an incomplete certificate on the key or the whole relation wins.
    A certificate also carries a half-open valid-time interval: it proves nothing about a valid
    instant outside that interval (registry v1). Partitions owned by connector scopes are certified
    only together with their move frontier: every partition of the same relation and source instance
    (a departure from one partition is reported by the destination's feed).
L7  Restores create a new lineage, so a snapshot identity from an earlier lineage never matches.

The readers return all candidate versions known at the requested epoch (and, for effective facts,
valid at the requested instant). Candidate selection is deliberately broad: the whole relation set
of the template, filtered only by the template's own fixed parameter where that is provably safe
(ownership ``service_id``). Narrower partition reads wait for the approved template registry v1.
"""

import hashlib
import json
import sqlite3
import uuid
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .issue_model import EntityId, Issue, IssuePriority, IssueQuery, IssueRelation, IssueResolversQuery, IssueStatus
from .issue_snapshot import IssueSnapshot, WorkflowMapping
from .model import FactReference, ServiceOwnersQuery, Snapshot, SnapshotPoint, TemporalFact, TimeBasis
from .store_codec import canonical, decode_version, encode_version, from_us, to_us

MIGRATIONS = Path(__file__).resolve().parents[1] / "migrations" / "ledger"
SCHEMA_VERSION = 1
WHOLE_RELATION = "*"
UNSCOPED_PARTITION = "<unscoped>"  # issue rows without a project (tide.dependencies.UNSCOPED)


class LedgerError(Exception):
    """Base class for ledger failures."""


class LedgerIntegrityError(LedgerError):
    """A write would violate a ledger invariant. Nothing was written."""


class IdempotencyConflict(LedgerError):
    """A unit ID was reused for a different payload. Nothing was written."""


class LedgerUnavailable(LedgerError):
    """The requested read cannot be certified (future epoch, ambiguous pin, corrupt metadata)."""


@dataclass(frozen=True, slots=True)
class CoverageClaim:
    relation: str
    partition_key: str  # canonical key value or WHOLE_RELATION
    complete: bool
    reason: str = "certified"
    since_epoch: int | None = None  # restore only: when the certificate became known (default 0)
    valid_from: datetime | None = None  # valid-time interval the claim speaks for; None = unbounded
    valid_to: datetime | None = None
    source_instance: str | None = None  # set when a connector scope issues the certificate
    scope_id: str | None = None
    generation: int | None = None       # reconciliation generation of that scope
    watermark: int | None = None        # source sequence the scope had applied through

    def __post_init__(self) -> None:
        if self.valid_from is not None and self.valid_to is not None and not self.valid_from < self.valid_to:
            raise ValueError("A certificate's valid-time interval must be non-empty.")


@dataclass(frozen=True, slots=True)
class PartitionCertificate:
    """One visible certificate of a partition, as read for a query point (audit and A1 metadata)."""

    relation: str
    partition_key: str
    complete: bool
    covers_valid_at: bool
    reason: str
    valid_from: datetime | None
    valid_to: datetime | None
    tx_from: int
    source_instance: str | None
    scope_id: str | None
    generation: int | None
    watermark: int | None

    @property
    def proves(self) -> bool:
        return self.complete and self.covers_valid_at


@dataclass(frozen=True, slots=True)
class Certification:
    """Certification of one required partition at a point, including its move frontier."""

    relation: str
    partition_key: str
    certified: bool
    frontier: tuple[tuple[str, str], ...]
    certificates: tuple[PartitionCertificate, ...]
    missing: tuple[tuple[str, str], ...]  # frontier partitions without a proving certificate
    # Freshness (0008): whether a connector scope owns any frontier partition, and the earliest source
    # time through which every owning scope's feed is known complete, as known at the read's epoch.
    freshness_tracked: bool = False
    fresh_through: datetime | None = None
    # Q-C1 (0009): the exact source-qualified partitions this answer required, and those not proven.
    required: tuple["RequiredPartition", ...] = ()
    unproven: tuple["RequiredPartition", ...] = ()


# --------------------------------------------------------------------------- Q-C1 source-qualified coverage

@dataclass(frozen=True, slots=True, order=True)
class ScopePartition:
    """One registered partition of one connector scope (0009 identity)."""

    source_instance: str
    scope_id: str
    partition_key: str
    registered_epoch: int


@dataclass(frozen=True, slots=True, order=True)
class RequiredPartition:
    """A partition that must be proven before absence (or completeness) can be certified.

    ``role``: ``covering`` (a partition of the instance that can hold the key), ``frontier`` (a sibling
    partition of the same relation and instance, which reports moves out of the covering one), ``direct``
    (direct claims: restore or fixture load, no owning scope), or ``unregistered`` (a publisher of the
    relation with no partition that can hold the key: it cannot vouch, so the requirement is unprovable).
    """

    source_instance: str | None
    scope_id: str | None
    relation: str
    partition_key: str
    role: str


def required_partitions(relation: str, key: str, known_epoch: int, partitions: Iterable[ScopePartition],
                        direct_present: bool, sources: Iterable[str] | None = None) -> tuple[RequiredPartition, ...]:
    """Q-C1: enumerate the exact source-qualified partitions an answer on ``(relation, key)`` requires.

    * Publishers are the source instances with a partition of ``relation`` registered by ``known_epoch``.
    * Unqualified (``sources`` None): EVERY publisher is required. A certificate of one instance never
      speaks for another, so a publisher with no partition that can hold ``key`` makes absence unprovable.
    * Qualified: the named instances plus every instance with a partition that can hold ``key`` (its facts
      are read too). A named instance that cannot hold ``key`` is unprovable.
    * A wildcard (``*``) partition expands only inside its own instance and scope.
    * Each required instance brings its whole move frontier for ``relation`` (every partition of every scope
      of that instance), each to be proven by its own scope's certificate.
    * Direct claims are required when present, or when there is no publisher at all (legacy behaviour).
    """
    visible = [p for p in partitions if p.registered_epoch <= known_epoch]
    by_instance: dict[str, list[ScopePartition]] = {}
    for p in visible:
        by_instance.setdefault(p.source_instance, []).append(p)
    covering = {i for i, ps in by_instance.items() if any(p.partition_key in (key, WHOLE_RELATION) for p in ps)}
    # A source-qualified key (an identity token ``<source instance>:<kind>:<native>``, e.g. a Jira project or a
    # GitHub repository token) names the one instance authoritative for it: identical native ids of two
    # instances are different keys. Any other key (an unqualified registry id, '*', '<unscoped>') may be held
    # by any publisher, so every publisher is required.
    named = sorted((i for i in by_instance if key.startswith(i + ":")), key=len, reverse=True)
    if sources is not None:
        instances = set(sources) | covering
    elif named:
        instances = {named[0]} | covering
    else:
        instances = set(by_instance)
    required: list[RequiredPartition] = []
    for instance in sorted(instances):
        ps = sorted(set(by_instance.get(instance, ())))
        if instance not in covering:
            required.append(RequiredPartition(instance, None, relation, key, "unregistered"))
            continue
        for p in ps:
            role = "covering" if p.partition_key in (key, WHOLE_RELATION) else "frontier"
            required.append(RequiredPartition(instance, p.scope_id, relation, p.partition_key, role))
    if direct_present or not by_instance:
        required.append(RequiredPartition(None, None, relation, key, "direct"))
    return tuple(required)


def _covers_at(row, valid_at_us: int | None) -> bool:
    if valid_at_us is None:
        return True
    return ((row["valid_from"] is None or row["valid_from"] <= valid_at_us)
            and (row["valid_to"] is None or valid_at_us < row["valid_to"]))


def certificates_for(requirement: RequiredPartition, key: str, certificates: Iterable) -> list:
    """Visible certificates that speak for one requirement: the issuing scope's own certificate of that
    partition, or, for direct claims, direct certificates on the key or the whole relation."""
    if requirement.role == "unregistered":
        return []
    if requirement.source_instance is None:
        return [c for c in certificates if c["source_instance"] is None
                and c["partition_key"] in (key, WHOLE_RELATION)]
    return [c for c in certificates if c["source_instance"] == requirement.source_instance
            and c["scope_id"] == requirement.scope_id and c["partition_key"] == requirement.partition_key]


def proven(requirement: RequiredPartition, key: str, certificates: Iterable, valid_at_us: int | None) -> bool:
    """L6 per requirement: some visible certificate, all complete and covering the valid instant."""
    rows = certificates_for(requirement, key, certificates)
    return bool(rows) and all(row["complete"] == 1 and _covers_at(row, valid_at_us) for row in rows)


@dataclass(frozen=True, slots=True)
class CommitReceipt:
    tenant: str
    epoch: int
    status: str  # 'applied' | 'duplicate'


@dataclass(frozen=True, slots=True)
class Fence:
    """Tenant heads captured in the same read view as an evaluation; rechecked at install (C-16)."""

    tenant: str
    lineage_id: str
    data_epoch: int
    policy_epoch: int
    coverage_generation: int
    mapping_generation: int


@dataclass(frozen=True, slots=True)
class TenantHeads:
    data_epoch: int
    policy_epoch: int
    coverage_generation: int
    mapping_generation: int


# --------------------------------------------------------------------------- migrations

def _statements(sql: str) -> Iterator[str]:
    buffer = ""
    for line in sql.splitlines(keepends=True):
        buffer += line
        if sqlite3.complete_statement(buffer):
            body = "\n".join(l for l in buffer.splitlines() if not l.strip().startswith("--")).strip()
            buffer = ""
            if body:
                yield body
    if any(l.strip() and not l.strip().startswith("--") for l in buffer.splitlines()):
        raise LedgerError("Migration ends with an incomplete statement.")


def apply_migrations(conn: sqlite3.Connection, directory: Path = MIGRATIONS) -> list[str]:
    """Apply pending migrations in order; refuse a modified, already-applied file."""
    conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations "
                 "(version TEXT PRIMARY KEY, checksum TEXT NOT NULL)")
    applied = dict(conn.execute("SELECT version, checksum FROM schema_migrations").fetchall())
    done = []
    for path in sorted(directory.glob("*.sql")):
        sql = path.read_text(encoding="utf-8")
        checksum = hashlib.sha256(sql.encode("utf-8")).hexdigest()
        if path.stem in applied:
            if applied[path.stem] != checksum:
                raise LedgerError(f"Migration {path.name} changed after it was applied; add a new migration.")
            continue
        conn.execute("BEGIN IMMEDIATE")
        try:
            for statement in _statements(sql):
                conn.execute(statement)
            conn.execute("INSERT INTO schema_migrations VALUES (?, ?)", (path.stem, checksum))
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        done.append(path.stem)
    return done


# --------------------------------------------------------------------------- read view

@dataclass(frozen=True, slots=True)
class ReadView:
    """One committed view. Valid only inside ``Ledger.read_view``."""

    conn: sqlite3.Connection
    tenant: str
    lineage_id: str
    head: int

    @property
    def snapshot_id(self) -> str:
        return f"{self.lineage_id}:{self.head}"

    def fence(self) -> Fence:
        row = self.conn.execute("SELECT * FROM tenant_heads WHERE tenant = ?", (self.tenant,)).fetchone()
        if row is None:
            return Fence(self.tenant, self.lineage_id, 0, 0, 0, 0)
        return Fence(self.tenant, self.lineage_id, row["data_epoch"], row["policy_epoch"],
                     row["coverage_generation"], row["mapping_generation"])

    def versions(self, relations: Iterable[str], point: SnapshotPoint, k1: str | None = None) -> tuple[TemporalFact, ...]:
        relations = tuple(relations)
        valid_at = to_us(point.valid_at)
        sql = (f"SELECT * FROM fact_versions WHERE tenant = ? AND relation IN ({','.join('?' * len(relations))}) "
               "AND tx_from <= ? AND (tx_to IS NULL OR ? < tx_to) "
               "AND (time_basis = 'observed' OR (valid_from <= ? AND (valid_to IS NULL OR ? < valid_to)))")
        params = [self.tenant, *relations, point.known_epoch, point.known_epoch, valid_at, valid_at]
        if k1 is not None:
            sql += " AND k1 = ?"
            params.append(k1)
        rows = self.conn.execute(sql + " ORDER BY relation, fact_id, version", params).fetchall()
        return tuple(decode_version(row) for row in rows)

    def membership_candidates(self, scope: str, point: SnapshotPoint) -> tuple[TemporalFact, ...]:
        """Issue rows that B0 membership can consider for ``scope``: rows in the scope, project-less rows and
        OBSERVED rows (which B0 admits whatever their project). Every other row is excluded by B0's own
        candidate filter, and L2 rules out the overlapping versions that could otherwise make it matter."""
        valid_at = to_us(point.valid_at)
        rows = self.conn.execute(
            "SELECT * FROM fact_versions WHERE tenant = ? AND relation = 'issue' "
            "AND (k2 = ? OR k2 IS NULL OR time_basis = 'observed') "
            "AND tx_from <= ? AND (tx_to IS NULL OR ? < tx_to) "
            "AND (time_basis = 'observed' OR (valid_from <= ? AND (valid_to IS NULL OR ? < valid_to))) "
            "ORDER BY relation, fact_id, version",
            (self.tenant, scope, point.known_epoch, point.known_epoch, valid_at, valid_at)).fetchall()
        return tuple(decode_version(row) for row in rows)

    def _scope_partitions(self, relation: str) -> list[ScopePartition]:
        return [ScopePartition(r["source_instance"], r["scope_id"], r["partition_key"], r["registered_epoch"] or 0)
                for r in self.conn.execute(
                    "SELECT source_instance, scope_id, partition_key, registered_epoch FROM scope_partitions "
                    "WHERE tenant = ? AND relation = ?", (self.tenant, relation))]

    def _visible_certificates(self, relation: str, known_epoch: int) -> list:
        return self.conn.execute(
            "SELECT * FROM coverage WHERE tenant = ? AND relation = ? AND tx_from <= ? "
            "AND (tx_to IS NULL OR ? < tx_to) ORDER BY source_instance, scope_id, partition_key",
            (self.tenant, relation, known_epoch, known_epoch)).fetchall()

    @staticmethod
    def _covers(row, valid_at_us: int | None) -> bool:
        return _covers_at(row, valid_at_us)

    def required(self, relation: str, key: str, known_epoch: int,
                 sources: Iterable[str] | None = None) -> tuple[RequiredPartition, ...]:
        """Q-C1: the exact source-qualified partitions an answer on ``(relation, key)`` requires."""
        certificates = self._visible_certificates(relation, known_epoch)
        direct = any(c["source_instance"] is None and c["partition_key"] in (key, WHOLE_RELATION)
                     for c in certificates)
        return required_partitions(relation, key, known_epoch, self._scope_partitions(relation), direct, sources)

    def _assess(self, relation: str, key: str, known_epoch: int, valid_at: datetime | None,
                sources: Iterable[str] | None, *, with_frontier: bool):
        certificates = self._visible_certificates(relation, known_epoch)
        direct = any(c["source_instance"] is None and c["partition_key"] in (key, WHOLE_RELATION)
                     for c in certificates)
        required = required_partitions(relation, key, known_epoch, self._scope_partitions(relation), direct, sources)
        if not with_frontier:
            required = tuple(r for r in required if r.role != "frontier")
        at = to_us(valid_at)
        unproven = tuple(r for r in required if not proven(r, key, certificates, at))
        return required, unproven, certificates

    def certified(self, relation: str, key: str, known_epoch: int, valid_at: datetime | None = None,
                  sources: Iterable[str] | None = None) -> bool:
        """L6 without the move frontier: every required covering and direct partition is proven by its own
        issuer's certificates (some visible, all complete, all covering ``valid_at``). Silence never proves
        absence, and one instance's certificate never proves another instance's partition (Q-C1)."""
        return not self._assess(relation, key, known_epoch, valid_at, sources, with_frontier=False)[1]

    def frontier(self, relation: str, key: str, known_epoch: int) -> tuple[tuple[str, str], ...]:
        """``(relation, partition_key)`` pairs that must be certified together with ``(relation, key)``:
        every partition of every required instance (moves out of one partition are reported by the
        destination's feed), or the key itself for a direct claim or an unprovable requirement."""
        keys = {r.partition_key for r in self.required(relation, key, known_epoch)}
        return tuple((relation, k) for k in sorted(keys | {key}))

    def certify(self, relation: str, key: str, point: SnapshotPoint, sources: Iterable[str] | None = None) -> bool:
        """``(relation, key)`` is certified at ``point``: every required source-qualified partition, including
        each required instance's move frontier, is proven by its own scope's certificates."""
        return not self._assess(relation, key, point.known_epoch, point.valid_at, sources, with_frontier=True)[1]

    def fresh_through(self, relation: str, key: str, known_epoch: int) -> tuple[bool, datetime | None]:
        """``(tracked, through)`` over the scopes owning the required partitions of ``(relation, key)``.

        ``tracked`` is False when no connector scope owns any required partition (direct claims carry
        no feed). Otherwise ``through`` is the minimum, over the owning scopes, of the freshness
        visible at ``known_epoch``; None if some owning scope has no freshness yet."""
        owners = {(r.source_instance, r.scope_id) for r in self.required(relation, key, known_epoch)
                  if r.source_instance is not None and r.scope_id is not None}
        if not owners:
            return False, None
        through = []
        for instance, scope_id in sorted(owners):
            row = self.conn.execute(
                "SELECT fresh_through FROM scope_freshness WHERE tenant = ? AND source_instance = ? AND scope_id = ? "
                "AND tx_from <= ? AND (tx_to IS NULL OR ? < tx_to)",
                (self.tenant, instance, scope_id, known_epoch, known_epoch)).fetchone()
            if row is None:
                return True, None
            through.append(row["fresh_through"])
        return True, from_us(min(through))

    def certify_fresh(self, relation: str, key: str, point: SnapshotPoint) -> bool:
        """``certify`` plus freshness: for connector-owned partitions, every owning scope's feed must be
        known complete through ``point.valid_at``. A certificate's interval may be open-ended, but the
        ledger cannot know source changes after its feeds last ran (the NOW/LATEST question, R-8)."""
        if not self.certify(relation, key, point):
            return False
        tracked, through = self.fresh_through(relation, key, point.known_epoch)
        return not tracked or (through is not None and point.valid_at <= through)

    def certification(self, relation: str, key: str, point: SnapshotPoint,
                      sources: Iterable[str] | None = None) -> Certification:
        """Explain ``certify``: every required source-qualified partition and the certificates relied on."""
        at = to_us(point.valid_at)
        required, unproven, visible = self._assess(relation, key, point.known_epoch, point.valid_at, sources,
                                                   with_frontier=True)
        seen, certificates = set(), []
        for requirement in required:
            for row in certificates_for(requirement, key, visible):
                ident = (row["source_instance"], row["scope_id"], row["partition_key"], row["tx_from"])
                if ident in seen:
                    continue
                seen.add(ident)
                certificates.append(PartitionCertificate(
                    row["relation"], row["partition_key"], row["complete"] == 1, self._covers(row, at), row["reason"],
                    from_us(row["valid_from"]), from_us(row["valid_to"]), row["tx_from"], row["source_instance"],
                    row["scope_id"], row["generation"], row["watermark"]))
        frontier = tuple((relation, k) for k in sorted({r.partition_key for r in required} | {key}))
        missing = tuple((relation, k) for k in sorted({r.partition_key for r in unproven}))
        tracked, through = self.fresh_through(relation, key, point.known_epoch)
        return Certification(relation, key, not unproven, frontier, tuple(certificates), missing,
                             tracked, through, required, unproven)

    def mapping(self, scope: EntityId, point: SnapshotPoint) -> WorkflowMapping | None:
        valid_at = to_us(point.valid_at)
        rows = self.conn.execute(
            "SELECT * FROM workflow_mappings WHERE tenant = ? AND scope = ? "
            "AND tx_from <= ? AND (tx_to IS NULL OR ? < tx_to) "
            "AND (valid_from IS NULL OR valid_from <= ?) AND (valid_to IS NULL OR ? < valid_to)",
            (self.tenant, scope.token, point.known_epoch, point.known_epoch, valid_at, valid_at)).fetchall()
        if len(rows) > 1:
            raise LedgerUnavailable("More than one workflow mapping is active for the scope.")
        if not rows:
            return None
        mapping = mapping_from_row(scope, rows[0])
        if mapping.identity.digest != rows[0]["digest"]:
            raise LedgerUnavailable("Stored mapping digest does not match its manifest.")
        return mapping


def mapping_from_row(scope: EntityId, row, *, tx_to: int | None | object = ...) -> WorkflowMapping:
    """Decode one ``workflow_mappings`` row; ``tx_to`` overrides the stored one (closing a revision)."""
    payload = json.loads(row["payload"])
    return WorkflowMapping(
        scope, row["revision"], {k: IssueStatus(v) for k, v in payload["status"].items()},
        {k: IssuePriority(v) for k, v in payload["priority"].items()},
        from_us(row["valid_from"]), from_us(row["valid_to"]), row["tx_from"],
        row["tx_to"] if tx_to is ... else tx_to)


# --------------------------------------------------------------------------- ledger

def policy_lineage(conn: sqlite3.Connection) -> str:
    """The current policy authority lineage, read on the caller's connection (and transaction)."""
    return conn.execute("SELECT policy_lineage_id FROM policy_authority").fetchone()[0]


class Ledger:
    """File-backed SQLite ledger. Each unit of work uses its own connection (WAL)."""

    def __init__(self, path: str | Path, *, migrations: Path = MIGRATIONS, synchronous: str = "FULL"):
        """``synchronous='FULL'`` (default) fsyncs every commit. ``NORMAL`` keeps WAL atomicity and
        application-crash safety but may lose the newest commits on power loss (tests, benchmarks)."""
        if synchronous not in ("FULL", "NORMAL"):
            raise ValueError("synchronous is FULL or NORMAL")
        self.synchronous = synchronous
        self.path = str(path)
        if self.path == ":memory:":
            raise ValueError("The ledger needs a file path so readers and writers get separate connections.")
        conn = self._connect()
        try:
            conn.execute("PRAGMA journal_mode = WAL")
            apply_migrations(conn, migrations)
            conn.execute("BEGIN IMMEDIATE")
            if conn.execute("SELECT 1 FROM ledger_meta").fetchone() is None:
                conn.execute("INSERT INTO ledger_meta VALUES (1, ?, ?)", (uuid.uuid4().hex, SCHEMA_VERSION))
            if conn.execute("SELECT 1 FROM policy_authority").fetchone() is None:
                conn.execute("INSERT INTO policy_authority (singleton, policy_lineage_id) VALUES (1, ?)",
                             ("policy:" + uuid.uuid4().hex,))
            conn.execute("COMMIT")
        finally:
            conn.close()
        # An idle anchor connection keeps the WAL open, so closing a unit's connection does not
        # checkpoint and delete the WAL each time (a large per-unit cost, notably on Windows).
        self._anchor = self._connect()

    def close(self) -> None:
        anchor, self._anchor = getattr(self, "_anchor", None), None
        if anchor is not None:
            anchor.close()

    def __enter__(self) -> "Ledger":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, isolation_level=None, timeout=10, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute(f"PRAGMA synchronous = {self.synchronous}")
        return conn

    # ---------------------------------------------------------------- units of work

    @contextmanager
    def read_view(self, tenant: str) -> Iterator[ReadView]:
        conn = self._connect()
        try:
            conn.execute("BEGIN")  # deferred: the first SELECT pins the WAL snapshot for every later read
            lineage = conn.execute("SELECT lineage_id FROM ledger_meta").fetchone()[0]
            head = conn.execute("SELECT COALESCE(MAX(epoch), 0) FROM commits").fetchone()[0]
            yield ReadView(conn, tenant, lineage, head)
            conn.execute("COMMIT")
        finally:
            conn.close()

    @contextmanager
    def _write(self) -> Iterator[sqlite3.Connection]:
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            try:
                yield conn
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
        finally:
            conn.close()

    @property
    def lineage_id(self) -> str:
        conn = self._connect()
        try:
            return conn.execute("SELECT lineage_id FROM ledger_meta").fetchone()[0]
        finally:
            conn.close()

    @property
    def policy_lineage_id(self) -> str:
        """The policy authority lineage, independent of the data lineage (C-17, migration 0007)."""
        conn = self._connect()
        try:
            return policy_lineage(conn)
        finally:
            conn.close()

    def head(self) -> int:
        conn = self._connect()
        try:
            return conn.execute("SELECT COALESCE(MAX(epoch), 0) FROM commits").fetchone()[0]
        finally:
            conn.close()

    def heads(self, tenant: str) -> TenantHeads:
        conn = self._connect()
        try:
            row = conn.execute("SELECT * FROM tenant_heads WHERE tenant = ?", (tenant,)).fetchone()
        finally:
            conn.close()
        if row is None:
            return TenantHeads(0, 0, 0, 0)
        return TenantHeads(row["data_epoch"], row["policy_epoch"], row["coverage_generation"], row["mapping_generation"])

    # ---------------------------------------------------------------- writes

    def restore(self, tenant: str, versions: Iterable[TemporalFact], *, head_epoch: int,
                coverage: Iterable[CoverageClaim] = (), mappings: Iterable[WorkflowMapping] = (),
                unit_id: str) -> CommitReceipt:
        """Bootstrap an empty ledger from trusted version images (restore or fixture load).

        Ledger-wide: versions may belong to any tenant; ``coverage`` and ``mappings`` belong to
        ``tenant``. Starts a new lineage (L7). Every version, certificate and mapping must be known at or
        before ``head_epoch``. All invariants are validated before anything is committed.
        """
        if type(head_epoch) is not int or head_epoch < 1:
            raise ValueError("A restore needs a positive head epoch.")
        versions, coverage, mappings = tuple(versions), tuple(coverage), tuple(mappings)
        with self._write() as conn:
            if conn.execute("SELECT 1 FROM commits LIMIT 1").fetchone():
                raise LedgerIntegrityError("Restore is only allowed into an empty ledger.")
            for fact in versions:  # a restore is ledger-wide, so other tenants' versions are kept
                if fact.tx_from > head_epoch or (fact.tx_to is not None and fact.tx_to > head_epoch):
                    raise LedgerIntegrityError("A restored version is newer than the restore head.")
                self._insert_version(conn, fact)
            for claim in coverage:
                since = 0 if claim.since_epoch is None else claim.since_epoch
                if not 0 <= since <= head_epoch:
                    raise LedgerIntegrityError("A coverage certificate is newer than the restore head.")
                self._write_coverage(conn, tenant, claim, since)
            for mapping in mappings:
                if mapping.scope.tenant != tenant or mapping.tx_from > head_epoch:
                    raise LedgerIntegrityError("A restored mapping belongs to another tenant or is too new.")
                self._insert_mapping(conn, tenant, mapping)
            by_tenant: dict[str, set[str]] = {}
            for fact in versions:
                by_tenant.setdefault(fact.key.tenant, set()).add(fact.key.fact_id)
            for owner, fact_ids in by_tenant.items():
                self._check_overlaps(conn, owner, fact_ids)
            conn.execute("UPDATE ledger_meta SET lineage_id = ?", (uuid.uuid4().hex,))
            self._record_commit(conn, tenant, head_epoch, "restore", unit_id,
                                self._unit_hash(versions, (), coverage, mappings))
            for owner in by_tenant.keys() - {tenant}:
                self._bump(conn, owner, data=True, coverage=False, mapping=False, epoch=head_epoch)
            self._bump(conn, tenant, data=tenant in by_tenant, coverage=bool(coverage), mapping=bool(mappings),
                       epoch=head_epoch)
            return CommitReceipt(tenant, head_epoch, "applied")

    def commit(self, tenant: str, epoch: int, *, insert: Iterable[TemporalFact] = (),
               close: Iterable[FactReference] = (), coverage: Iterable[CoverageClaim] = (),
               unit_id: str) -> CommitReceipt:
        """One atomic unit at ``epoch`` (> head): new versions, closures and coverage changes."""
        insert, close, coverage = tuple(insert), tuple(close), tuple(coverage)
        unit_hash = self._unit_hash(insert, close, coverage, ())
        with self._write() as conn:
            duplicate = self._duplicate(conn, unit_id, unit_hash, tenant)
            if duplicate is not None:
                return duplicate
            head = conn.execute("SELECT COALESCE(MAX(epoch), 0) FROM commits").fetchone()[0]
            if type(epoch) is not int or epoch <= head:
                raise LedgerIntegrityError(f"Commit epoch {epoch} is not above the head {head}.")
            touched = set()
            for reference in close:
                if reference.tenant != tenant:
                    raise LedgerIntegrityError("A closure targets another tenant.")
                row = conn.execute("SELECT tx_to FROM fact_versions WHERE tenant = ? AND fact_id = ? AND version = ?",
                                   (tenant, reference.fact_id, reference.version)).fetchone()
                if row is None or row["tx_to"] is not None:
                    raise LedgerIntegrityError("Only an existing, open version can be closed.")
                conn.execute("UPDATE fact_versions SET tx_to = ? WHERE tenant = ? AND fact_id = ? AND version = ?",
                             (epoch, tenant, reference.fact_id, reference.version))
                touched.add(reference.fact_id)
            for fact in insert:
                self._require_tenant(fact, tenant)
                if fact.tx_from != epoch or fact.tx_to is not None:
                    raise LedgerIntegrityError("A new version must start at the commit epoch and be open.")
                self._insert_version(conn, fact)
                touched.add(fact.key.fact_id)
            for claim in coverage:
                self._write_coverage(conn, tenant, claim, epoch)
            self._check_overlaps(conn, tenant, touched)
            self._record_commit(conn, tenant, epoch, "versions" if (insert or close or coverage) else "checkpoint",
                                unit_id, unit_hash)
            self._bump(conn, tenant, data=bool(insert or close), coverage=bool(coverage), mapping=False, epoch=epoch)
            return CommitReceipt(tenant, epoch, "applied")

    def apply_version_images(self, tenant: str, epoch: int, images: Iterable[TemporalFact], *,
                             unit_id: str) -> CommitReceipt:
        """Commit externally supplied version images: classify each as insert, closure or duplicate."""
        images = tuple(images)
        conn = self._connect()
        try:
            stored = {}
            for fact in images:
                row = conn.execute("SELECT * FROM fact_versions WHERE tenant = ? AND fact_id = ? AND version = ?",
                                   (tenant, fact.key.fact_id, fact.key.version)).fetchone()
                stored[fact.key] = row
        finally:
            conn.close()
        insert, close = [], []
        for fact in images:
            row = stored[fact.key]
            if row is None:
                insert.append(fact)
                continue
            encoded = encode_version(fact)
            if encoded["content_hash"] != row["content_hash"]:
                raise LedgerIntegrityError("A version image changes an existing version's content.")
            if row["tx_to"] == fact.tx_to:
                continue  # identical re-delivery
            if row["tx_to"] is None and fact.tx_to == epoch:
                close.append(fact.key)
            else:
                raise LedgerIntegrityError("A version image changes an existing closure.")
        return self.commit(tenant, epoch, insert=insert, close=close, unit_id=unit_id)

    # ---------------------------------------------------------------- helpers

    @staticmethod
    def _require_tenant(fact: TemporalFact, tenant: str) -> None:
        if fact.key.tenant != tenant:
            raise LedgerIntegrityError("A version belongs to another tenant.")

    @staticmethod
    def _insert_version(conn: sqlite3.Connection, fact: TemporalFact) -> None:
        row = encode_version(fact)
        existing = conn.execute("SELECT content_hash, tx_to FROM fact_versions WHERE tenant = ? AND fact_id = ? "
                                "AND version = ?", (row["tenant"], row["fact_id"], row["version"])).fetchone()
        if existing is not None:
            if existing["content_hash"] == row["content_hash"] and existing["tx_to"] == row["tx_to"]:
                return  # L1: identical re-delivery
            raise LedgerIntegrityError(f"Version {row['fact_id']}@{row['version']} already exists with other content.")
        columns = list(row)
        conn.execute(f"INSERT INTO fact_versions ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})",
                     [row[c] for c in columns])

    @staticmethod
    def _check_overlaps(conn: sqlite3.Connection, tenant: str, fact_ids: Iterable[str]) -> None:
        """L2: effective versions of one fact may not overlap in both valid and transaction time."""
        for fact_id in fact_ids:
            rows = conn.execute("SELECT version, valid_from, valid_to, tx_from, tx_to FROM fact_versions "
                                "WHERE tenant = ? AND fact_id = ? AND time_basis = 'effective'",
                                (tenant, fact_id)).fetchall()
            for i, a in enumerate(rows):
                for b in rows[i + 1:]:
                    valid = (a["valid_to"] is None or b["valid_from"] < a["valid_to"]) and \
                            (b["valid_to"] is None or a["valid_from"] < b["valid_to"])
                    known = (a["tx_to"] is None or b["tx_from"] < a["tx_to"]) and \
                            (b["tx_to"] is None or a["tx_from"] < b["tx_to"])
                    if valid and known:
                        raise LedgerIntegrityError(
                            f"Overlapping effective versions {a['version']} and {b['version']} of fact {fact_id}.")

    @staticmethod
    def _write_coverage(conn: sqlite3.Connection, tenant: str, claim: CoverageClaim, epoch: int) -> None:
        # Q-C1 (0009): a certificate supersedes only the previous certificate of the SAME issuer (scope, or
        # direct claims); another instance's certificate of an identical key is a different partition.
        issuer = ("AND source_instance IS ? AND scope_id IS ?", (claim.source_instance, claim.scope_id))
        conn.execute("UPDATE coverage SET tx_to = ? WHERE tenant = ? AND relation = ? AND partition_key = ? "
                     f"AND tx_to IS NULL AND tx_from < ? {issuer[0]}",
                     (epoch, tenant, claim.relation, claim.partition_key, epoch, *issuer[1]))
        if conn.execute("SELECT 1 FROM coverage WHERE tenant = ? AND relation = ? AND partition_key = ? "
                        f"AND tx_to IS NULL {issuer[0]}", (tenant, claim.relation, claim.partition_key,
                                                           *issuer[1])).fetchone():
            raise LedgerIntegrityError("Two coverage certificates for one partition in the same unit.")
        conn.execute("INSERT INTO coverage (tenant, relation, partition_key, complete, reason, tx_from, tx_to, "
                     "valid_from, valid_to, source_instance, scope_id, generation, watermark) "
                     "VALUES (?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, ?, ?, ?)",
                     (tenant, claim.relation, claim.partition_key, int(claim.complete), claim.reason, epoch,
                      to_us(claim.valid_from), to_us(claim.valid_to), claim.source_instance, claim.scope_id,
                      claim.generation, claim.watermark))

    @staticmethod
    def _insert_mapping(conn: sqlite3.Connection, tenant: str, mapping: WorkflowMapping) -> None:
        payload = canonical({"status": {k: v.value for k, v in mapping.status.items()},
                             "priority": {k: v.value for k, v in mapping.priority.items()}})
        try:
            conn.execute("INSERT INTO workflow_mappings VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                         (tenant, mapping.scope.token, mapping.revision, mapping.identity.digest, payload,
                          to_us(mapping.valid_from), to_us(mapping.valid_to), mapping.tx_from, mapping.tx_to))
        except sqlite3.IntegrityError as error:
            raise LedgerIntegrityError("A mapping revision already exists for the scope.") from error

    @staticmethod
    def _unit_hash(insert, close, coverage, mappings) -> str:
        return hashlib.sha256(canonical({
            "insert": sorted(encode_version(f)["content_hash"] + f":{f.tx_to}" for f in insert),
            "close": sorted(f"{r.tenant}|{r.fact_id}|{r.version}" for r in close),
            "coverage": sorted(f"{c.relation}|{c.partition_key}|{c.complete}|{c.reason}|{c.since_epoch}"
                               + ("" if c.valid_from is None and c.valid_to is None  # pre-0006 hashes unchanged
                                  else f"|{to_us(c.valid_from)}|{to_us(c.valid_to)}") for c in coverage),
            "mappings": sorted(f"{m.scope.token}|{m.identity.digest}" for m in mappings),
        }).encode("utf-8")).hexdigest()

    @staticmethod
    def _duplicate(conn, unit_id: str, unit_hash: str, tenant: str) -> CommitReceipt | None:
        row = conn.execute("SELECT epoch, tenant, payload_hash FROM commits WHERE unit_id = ?", (unit_id,)).fetchone()
        if row is None:
            return None
        if row["payload_hash"] != unit_hash or row["tenant"] != tenant:
            raise IdempotencyConflict(f"Unit {unit_id!r} was already committed with a different payload.")
        return CommitReceipt(tenant, row["epoch"], "duplicate")

    @staticmethod
    def _record_commit(conn, tenant: str, epoch: int, kind: str, unit_id: str, unit_hash: str) -> None:
        try:
            conn.execute("INSERT INTO commits VALUES (?, ?, ?, ?, ?)", (epoch, tenant, kind, unit_id, unit_hash))
        except sqlite3.IntegrityError as error:
            raise IdempotencyConflict(f"Unit {unit_id!r} or epoch {epoch} is already used.") from error

    @staticmethod
    def _bump(conn, tenant: str, *, data: bool, coverage: bool, mapping: bool, epoch: int) -> None:
        conn.execute("INSERT INTO tenant_heads (tenant) VALUES (?) ON CONFLICT (tenant) DO NOTHING", (tenant,))
        if data:
            conn.execute("UPDATE tenant_heads SET data_epoch = ? WHERE tenant = ?", (epoch, tenant))
        if coverage:
            conn.execute("UPDATE tenant_heads SET coverage_generation = coverage_generation + 1 WHERE tenant = ?",
                         (tenant,))
        if mapping:
            conn.execute("UPDATE tenant_heads SET mapping_generation = mapping_generation + 1 WHERE tenant = ?",
                         (tenant,))


# --------------------------------------------------------------------------- certified readers

_ISSUE_RELATIONS = tuple(relation.value for relation in IssueRelation)


class SqliteSnapshotReader:
    """``SnapshotReader`` for ``service_owners`` over one ledger read view (C-04, C-05)."""

    def __init__(self, ledger: Ledger):
        self.ledger = ledger

    def __call__(self, *, tenant: str, query: ServiceOwnersQuery, point: SnapshotPoint) -> Snapshot:
        return self.snapshot_and_fence(tenant=tenant, query=query, point=point)[0]

    def snapshot_and_fence(self, *, tenant: str, query: ServiceOwnersQuery,
                           point: SnapshotPoint) -> tuple[Snapshot, Fence]:
        """The snapshot and the install fence from ONE read view (no commit can fall between them)."""
        with self.ledger.read_view(tenant) as view:
            if point.known_epoch > view.head:
                raise LedgerUnavailable("The requested epoch is not committed.")
            facts = view.versions(("ownership",), point, k1=query.service_id)
            complete = view.certify("ownership", query.service_id, point)
            return Snapshot(tenant, query, point, complete, facts, snapshot_id=view.snapshot_id,
                            committed_epoch=view.head), view.fence()

    def certification(self, *, tenant: str, query: ServiceOwnersQuery, point: SnapshotPoint) -> Certification:
        with self.ledger.read_view(tenant) as view:
            return view.certification("ownership", query.service_id, point)


class SqliteIssueSnapshotReader:
    """``IssueSnapshotReader`` for the three issue templates over one ledger read view."""

    def __init__(self, ledger: Ledger):
        self.ledger = ledger

    def __call__(self, *, tenant: str, query: IssueQuery, point: SnapshotPoint) -> IssueSnapshot:
        return self.snapshot_and_fence(tenant=tenant, query=query, point=point)[0]

    def snapshot_and_fence(self, *, tenant: str, query: IssueQuery,
                           point: SnapshotPoint) -> tuple[IssueSnapshot, Fence]:
        with self.ledger.read_view(tenant) as view:
            if point.known_epoch > view.head:
                raise LedgerUnavailable("The requested epoch is not committed.")
            mapping = None
            if isinstance(query, IssueResolversQuery):
                facts = view.versions(_ISSUE_RELATIONS, point)
                keys = {IssueRelation.ISSUE: query.issue_id, IssueRelation.RESOLVES: query.issue_id,
                        IssueRelation.COMMIT_WITH_AUTHOR: WHOLE_RELATION, IssueRelation.AUTHOR: WHOLE_RELATION}
            else:
                scope = query.scope_for(tenant)
                facts = view.membership_candidates(scope.token, point)
                keys = {IssueRelation.ISSUE: scope.token}
                mapping = view.mapping(scope, point)
            covered = {relation for relation, key in keys.items() if view.certify(relation.value, key, point)}
            if isinstance(query, IssueResolversQuery) and IssueRelation.ISSUE not in covered:
                # The issue is also covered by the partition holding it: its project (or <unscoped>).
                rows = [f for f in facts if isinstance(f.fields, Issue) and f.fields.issue_id.token == query.issue_id]
                keys_of = {UNSCOPED_PARTITION if f.fields.project_id is None else f.fields.project_id.token for f in rows}
                if rows and all(view.certify("issue", key, point) for key in keys_of):
                    covered.add(IssueRelation.ISSUE)
            covered = frozenset(covered)
            return IssueSnapshot(tenant, query, point, covered, facts, snapshot_id=view.snapshot_id,
                                 committed_epoch=view.head, mapping=mapping), view.fence()

    def certification(self, *, tenant: str, query: IssueQuery, point: SnapshotPoint) -> tuple[Certification, ...]:
        """Per-relation certification report for the template's required partitions (audit, A1 metadata)."""
        with self.ledger.read_view(tenant) as view:
            if isinstance(query, IssueResolversQuery):
                keys = ((IssueRelation.ISSUE, query.issue_id), (IssueRelation.RESOLVES, query.issue_id),
                        (IssueRelation.COMMIT_WITH_AUTHOR, WHOLE_RELATION), (IssueRelation.AUTHOR, WHOLE_RELATION))
            else:
                keys = ((IssueRelation.ISSUE, query.scope_for(tenant).token),)
            return tuple(view.certification(relation.value, key, point) for relation, key in keys)
