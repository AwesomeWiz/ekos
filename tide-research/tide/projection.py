"""Outbox -> graph projection (temporal Neo4j graph; proposal r1 §2.9).

The ledger is the source of truth; a projection is a derived, rebuildable index. Delivery is
at-least-once from the transactional outbox, so every sink operation is idempotent:

    upsert_version(tenant, row)                 MERGE by (tenant, fact_id, version)
    close_version(tenant, fact_id, version, e)  set tx_to = e once (never reopens, never moves)

Ordering: the worker applies messages in outbox order and stops a batch at the first retryable
failure, so a later change never overtakes an earlier one. A message that exhausts its attempts
is dead-lettered; the projection is then marked ``degraded`` and must be rebuilt from the ledger
(``rebuild``), because skipping a change can leave it permanently wrong.

Projection reads are NOT certified: they carry no coverage. Exact answers come from the ledger
readers; graph queries over Neo4j are for exploration and must match ``tide.graph`` on parity checks.
"""

import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Protocol

from .graph import RELATIONS
from .maintenance import Maintenance
from .store import Ledger


class GraphSink(Protocol):
    def reset(self) -> None: ...
    def upsert_version(self, tenant: str, row: dict) -> None: ...
    def close_version(self, tenant: str, fact_id: str, version: str, tx_to: int) -> None: ...


class ProjectionError(RuntimeError):
    pass


_ROW_KEYS = ("fact_id", "version", "relation", "k1", "k2", "fields", "valid_from", "valid_to", "tx_from", "tx_to",
             "time_basis", "resource_id")


def _row(source) -> dict:
    return {key: source[key] for key in _ROW_KEYS}


# ---------------------------------------------------------------- reference sink

@dataclass
class InMemoryGraphSink:
    """Reference sink: the exact version table a correct projection must hold."""

    versions: dict[tuple[str, str, str], dict] = field(default_factory=dict)

    def reset(self) -> None:
        self.versions.clear()

    def upsert_version(self, tenant: str, row: dict) -> None:
        key = (tenant, row["fact_id"], row["version"])
        existing = self.versions.get(key)
        incoming = _row(row)
        if existing is not None:
            if {k: v for k, v in existing.items() if k != "tx_to"} != {k: v for k, v in incoming.items() if k != "tx_to"}:
                raise ProjectionError(f"Version {key} redelivered with other content.")
            if existing["tx_to"] is not None:
                return  # already closed by a later message; never reopen
        self.versions[key] = incoming

    def close_version(self, tenant: str, fact_id: str, version: str, tx_to: int) -> None:
        row = self.versions.get((tenant, fact_id, version))
        if row is None:
            raise ProjectionError(f"Close of unknown version {fact_id}@{version}; the projection needs a rebuild.")
        if row["tx_to"] is None:
            row["tx_to"] = tx_to
        elif row["tx_to"] != tx_to:
            raise ProjectionError(f"Version {fact_id}@{version} closed twice at different epochs.")


# ---------------------------------------------------------------- Neo4j sink

CONSTRAINTS = (
    "CREATE CONSTRAINT tide_entity IF NOT EXISTS FOR (n:Entity) REQUIRE (n.tenant, n.key) IS UNIQUE",
    "CREATE CONSTRAINT tide_version IF NOT EXISTS FOR (v:FactVersion) REQUIRE (v.tenant, v.fact_id, v.version) IS UNIQUE",
)

UPSERT_VERSION = """
MERGE (v:FactVersion {tenant: $tenant, fact_id: $fact_id, version: $version})
  ON CREATE SET v.relation = $relation, v.fields = $fields, v.valid_from = $valid_from, v.valid_to = $valid_to,
                v.tx_from = $tx_from, v.tx_to = $tx_to, v.time_basis = $time_basis, v.resource_id = $resource_id
MERGE (s:Entity {tenant: $tenant, key: $k1})
MERGE (v)-[:SUBJECT]->(s)
"""

UPSERT_EDGE = """
MATCH (v:FactVersion {tenant: $tenant, fact_id: $fact_id, version: $version})-[:SUBJECT]->(s:Entity)
MERGE (o:Entity {tenant: $tenant, key: $k2})
MERGE (v)-[:OBJECT]->(o)
MERGE (s)-[r:FACT {tenant: $tenant, fact_id: $fact_id, version: $version}]->(o)
  ON CREATE SET r.label = $label, r.valid_from = $valid_from, r.valid_to = $valid_to, r.tx_from = $tx_from,
                r.tx_to = $tx_to, r.time_basis = $time_basis
"""

CLOSE = """
MATCH (v:FactVersion {tenant: $tenant, fact_id: $fact_id, version: $version})
SET v.tx_to = coalesce(v.tx_to, $tx_to)
WITH v
OPTIONAL MATCH ()-[r:FACT {tenant: $tenant, fact_id: $fact_id, version: $version}]->()
SET r.tx_to = coalesce(r.tx_to, $tx_to)
RETURN count(v) AS matched
"""

RESET = "MATCH (n) WHERE n:Entity OR n:FactVersion DETACH DELETE n"

# Exploration query (uncertified): edges of one entity at a bitemporal point.
EDGES_AT = """
MATCH (s:Entity {tenant: $tenant, key: $key})-[r:FACT]->(o:Entity)
WHERE r.tx_from <= $known_epoch AND (r.tx_to IS NULL OR $known_epoch < r.tx_to)
  AND (r.time_basis = 'observed' OR (r.valid_from <= $valid_at AND (r.valid_to IS NULL OR $valid_at < r.valid_to)))
RETURN r.label AS label, o.key AS target, r.fact_id AS fact_id, r.version AS version
ORDER BY label, target, fact_id, version
"""


class Neo4jGraphSink:
    """Writes through an injected ``neo4j`` driver (``driver.session().execute_write``).

    Times are stored as microseconds since the Unix epoch, as in the ledger, so temporal filters
    compare integers. Not exercised against a live server in this repository's tests.
    """

    def __init__(self, driver, *, database: str | None = None):
        self.driver = driver
        self.database = database

    def _write(self, query: str, **params):
        return self._transaction([(query, params)])[-1]

    def _transaction(self, statements: list[tuple[str, dict]]) -> list:
        """Run statements in ONE write transaction (retried as a whole by the driver)."""
        def work(tx):
            return [tx.run(query, **params).data() for query, params in statements]
        with self.driver.session(database=self.database) as session:
            return session.execute_write(work)

    def ensure_schema(self) -> None:
        for statement in CONSTRAINTS:
            self._write(statement)

    def reset(self) -> None:
        self._write(RESET)

    def upsert_version(self, tenant: str, row: dict) -> None:
        params = {"tenant": tenant, "label": RELATIONS.get(row["relation"]), **_row(row)}
        statements = [(UPSERT_VERSION, params)]
        if params["k2"] is not None and params["label"] is not None:
            statements.append((UPSERT_EDGE, params))
        self._transaction(statements)

    def close_version(self, tenant: str, fact_id: str, version: str, tx_to: int) -> None:
        result = self._write(CLOSE, tenant=tenant, fact_id=fact_id, version=version, tx_to=tx_to)
        if result and result[0].get("matched") == 0:
            raise ProjectionError(f"Close of unknown version {fact_id}@{version}; the projection needs a rebuild.")


# ---------------------------------------------------------------- worker

@dataclass(frozen=True, slots=True)
class RunReport:
    applied: int
    retrying: bool
    dead_lettered: tuple[int, ...]
    degraded: bool


def apply_message(sink: GraphSink, message: dict) -> None:
    payload, tenant, epoch = message["payload"], message["tenant"], message["epoch"]
    if message["topic"] == "ledger.change":
        deltas = [payload["delta"]] if payload.get("delta") else []
    elif message["topic"] == "ledger.reconcile":
        deltas = payload["deltas"]
    else:
        return  # policy and other topics carry no graph structure
    for delta in deltas:
        for version in delta["closed"]:
            sink.close_version(tenant, delta["fact_id"], version, epoch)
        for row in delta["inserted"]:
            sink.upsert_version(tenant, row)


class ProjectionWorker:
    def __init__(self, maintenance: Maintenance, sink: GraphSink, *, name: str = "graph", batch: int = 100,
                 max_attempts: int = 5):
        self.m, self.sink, self.name, self.batch, self.max_attempts = maintenance, sink, name, batch, max_attempts

    def lineage_mismatch(self) -> bool:
        """True when the projection was built from another ledger lineage (e.g. before a restore)."""
        built = self.m.projection_state(self.name).get("lineage_id")
        return built is not None and built != self.m.ledger.lineage_id

    @property
    def degraded(self) -> bool:
        return bool(self.m.dead_letters(self.name)) or self.lineage_mismatch()

    def run_once(self) -> RunReport:
        if self.lineage_mismatch():  # the sink may hold changes the restored ledger never made
            return RunReport(0, False, (), True)
        applied, dead = 0, []
        for message in self.m.outbox_fetch(self.name, self.batch):
            try:
                apply_message(self.sink, message)
            except Exception as error:  # the sink is external: any failure is a delivery failure
                outcome = self.m.outbox_fail(self.name, message["seq"], f"{type(error).__name__}: {error}",
                                             max_attempts=self.max_attempts)
                if outcome == "retry":
                    return RunReport(applied, True, tuple(dead), self.degraded)
                dead.append(message["seq"])
                continue
            self.m.outbox_ack(self.name, message["seq"], message["epoch"])
            applied += 1
        return RunReport(applied, False, tuple(dead), self.degraded)

    def drain(self, *, max_rounds: int = 1000) -> int:
        total = 0
        for _ in range(max_rounds):
            report = self.run_once()
            total += report.applied
            if report.retrying or report.applied == 0:
                break
        return total

    def rebuild(self, ledger: Ledger) -> int:
        """Reset the sink and load every version of every tenant from ONE ledger read view, then move
        the watermark to the newest outbox message in that view and clear this projection's dead letters."""
        conn = ledger._connect()
        try:
            conn.execute("BEGIN")
            rows = conn.execute("SELECT * FROM fact_versions ORDER BY tenant, fact_id, version").fetchall()
            last = conn.execute("SELECT COALESCE(MAX(seq), 0), COALESCE(MAX(epoch), 0) FROM outbox").fetchone()
            lineage = conn.execute("SELECT lineage_id FROM ledger_meta").fetchone()[0]
            conn.execute("COMMIT")
        finally:
            conn.close()
        self.sink.reset()
        for row in rows:
            self.sink.upsert_version(row["tenant"], _row(row))
        with ledger._write() as w:
            w.execute("DELETE FROM dead_letters WHERE projection = ?", (self.name,))
            w.execute("DELETE FROM delivery_attempts WHERE projection = ?", (self.name,))
            w.execute("INSERT INTO projection_state (projection) VALUES (?) ON CONFLICT (projection) DO NOTHING",
                      (self.name,))
            w.execute("UPDATE projection_state SET last_seq = ?, last_epoch = ?, last_error = NULL, lineage_id = ? "
                      "WHERE projection = ?", (last[0], last[1], lineage, self.name))
        return len(rows)


def ledger_versions(ledger: Ledger) -> dict[tuple[str, str, str], dict]:
    """The ledger's version table in the reference sink's shape (for parity checks)."""
    conn = ledger._connect()
    try:
        return {(r["tenant"], r["fact_id"], r["version"]): _row(r) for r in conn.execute("SELECT * FROM fact_versions")}
    finally:
        conn.close()


def decode_fields(row: dict) -> dict:
    return json.loads(row["fields"])


__all__: Iterable[str] = ("GraphSink", "InMemoryGraphSink", "Neo4jGraphSink", "ProjectionWorker", "RunReport",
                          "apply_message", "ledger_versions", "EDGES_AT")
