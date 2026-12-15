"""Opt-in: the Neo4j projection sink against a REAL Neo4j server (no recording driver).

Skipped unless all of these are set (separate names from the CLI's NEO4J_*, so a real deployment is
never picked up by accident; the test wipes every Entity and FactVersion node in the database):

    TIDE_NEO4J_TEST_URI        e.g. bolt://127.0.0.1:17687 of a throwaway container
    TIDE_NEO4J_TEST_USERNAME
    TIDE_NEO4J_TEST_PASSWORD

and the ``neo4j`` Python driver is importable. Checks that the drained projection holds exactly the
ledger's version table, that temporal edge reads agree with the ledger, that redelivery is idempotent
and that a restore (new lineage) blocks projection until a rebuild.
"""

import os
import random

import pytest

from test_maintenance_a2 import AT, P, Q, T, T0, World, draft
from tide.model import TimeBasis
from tide.store import LedgerIntegrityError
from tide.ops import backup, restore
from tide.projection import EDGES_AT, Neo4jGraphSink, ProjectionWorker, ledger_versions
from tide.maintenance import Maintenance
from tide.store import Ledger
from tide.store_codec import to_us

NAMES = ("TIDE_NEO4J_TEST_URI", "TIDE_NEO4J_TEST_USERNAME", "TIDE_NEO4J_TEST_PASSWORD")
neo4j = pytest.importorskip("neo4j", reason="neo4j driver not installed")
pytestmark = pytest.mark.skipif(not all(os.environ.get(n) for n in NAMES),
                                reason="set TIDE_NEO4J_TEST_URI/_USERNAME/_PASSWORD for a throwaway Neo4j")

READ_VERSIONS = """
MATCH (v:FactVersion {tenant: $tenant})-[:SUBJECT]->(s:Entity)
OPTIONAL MATCH (v)-[:OBJECT]->(o:Entity)
RETURN v.fact_id AS fact_id, v.version AS version, v.relation AS relation, s.key AS k1, o.key AS k2,
       v.fields AS fields, v.valid_from AS valid_from, v.valid_to AS valid_to, v.tx_from AS tx_from,
       v.tx_to AS tx_to, v.time_basis AS time_basis, v.resource_id AS resource_id
"""


def churn(world, rng, steps, round_):
    """Random upserts, moves, deletes and lossy reconciliations (reconciliation ids unique per round)."""
    for step in range(steps):
        n, version = rng.randint(1, 5), 1000 + 100 * round_ + step
        try:
            if rng.random() < 0.7:
                world.upsert(draft(n, version, rng.choice([P, Q, None]), rng.choice("19"), basis=TimeBasis.EFFECTIVE))
            elif world.facts:
                world.delete(rng.choice(sorted(world.facts)))
            if rng.random() < 0.1:
                scope = rng.choice(sorted(world.seq))
                snapshot = world.scope_snapshot(scope)
                if snapshot:
                    snapshot.pop(rng.choice(sorted(snapshot)))
                world.reconcile(scope, f"synthetic:rec:{round_}:{step}", snapshot)
        except LedgerIntegrityError:
            continue


@pytest.fixture(scope="module")
def driver():
    d = neo4j.GraphDatabase.driver(os.environ["TIDE_NEO4J_TEST_URI"],
                                   auth=(os.environ["TIDE_NEO4J_TEST_USERNAME"], os.environ["TIDE_NEO4J_TEST_PASSWORD"]))
    d.verify_connectivity()
    yield d
    d.close()


def projected(driver):
    with driver.session() as session:
        rows = session.run(READ_VERSIONS, tenant=T).data()
    return {(T, r["fact_id"], r["version"]): r for r in rows}


def expected_edges(ledger, key, valid_at, known_epoch):
    out = []
    for (_, fact_id, version), row in ledger_versions(ledger).items():
        if row["k1"] != key or row["k2"] is None or row["relation"] != "issue":
            continue
        known = row["tx_from"] <= known_epoch and (row["tx_to"] is None or known_epoch < row["tx_to"])
        valid = row["time_basis"] == "observed" or (
            row["valid_from"] <= valid_at and (row["valid_to"] is None or valid_at < row["valid_to"]))
        if known and valid:
            out.append({"label": "IN_PROJECT", "target": row["k2"], "fact_id": fact_id, "version": version})
    return sorted(out, key=lambda e: (e["label"], e["target"], e["fact_id"], e["version"]))


@pytest.mark.parametrize("seed", range(3))
def test_live_projection_equals_the_ledger_and_reads_agree(tmp_path, driver, seed):
    world = World(tmp_path / "l.db")
    sink = Neo4jGraphSink(driver)
    sink.ensure_schema()
    worker = ProjectionWorker(world.m, sink, batch=5)
    worker.rebuild(world.ledger)
    rng = random.Random(seed)
    for round_ in range(3):
        churn(world, rng, 12, round_)
        worker.drain()
        assert projected(driver) == ledger_versions(world.ledger)
    head = world.ledger.head()
    keys = {row["k1"] for row in ledger_versions(world.ledger).values() if row["relation"] == "issue"}
    with driver.session() as session:
        for key in sorted(keys):
            for known in (max(1, head - 5), head):
                got = session.run(EDGES_AT, tenant=T, key=key, valid_at=to_us(AT), known_epoch=known).data()
                assert got == expected_edges(world.ledger, key, to_us(AT), known), (key, known)
    world.ledger.close()


def test_live_redelivery_is_idempotent_and_restore_requires_rebuild(tmp_path, driver):
    world = World(tmp_path / "l.db")
    sink = Neo4jGraphSink(driver)
    sink.ensure_schema()
    worker = ProjectionWorker(world.m, sink)
    worker.rebuild(world.ledger)
    world.upsert(draft(1, 1, P))
    world.upsert(draft(1, 2, Q))
    worker.drain()
    snapshot = projected(driver)
    for message in world.m.outbox_fetch("replay-all", 1000):      # deliver everything again
        from tide.projection import apply_message
        apply_message(sink, message)
    assert projected(driver) == snapshot == ledger_versions(world.ledger)
    assert backup(world.ledger, tmp_path / "b.db").ok
    restore(tmp_path / "b.db", tmp_path / "r.db")
    with Ledger(tmp_path / "r.db") as restored:
        moved = ProjectionWorker(Maintenance(restored), sink)
        assert moved.degraded and moved.run_once().degraded          # blocked until rebuilt
        moved.rebuild(restored)
        assert not moved.degraded and projected(driver) == ledger_versions(restored)
    world.ledger.close()
