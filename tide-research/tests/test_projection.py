"""Outbox -> graph projection: idempotence, ordering, dead letters, rebuild, Neo4j statement shape."""

import random

import pytest

from test_maintenance_a2 import P, Q, SCOPES, World, draft
from tide.model import TimeBasis
from tide.projection import (
    UPSERT_EDGE, UPSERT_VERSION, InMemoryGraphSink, Neo4jGraphSink, ProjectionError, ProjectionWorker, ledger_versions,
)
from tide.store import LedgerIntegrityError


def churn(world, rng, steps=40):
    version = 1000
    for step in range(steps):
        version += 1
        n = rng.randint(1, 5)
        try:
            if rng.random() < 0.7:
                project = rng.choice([P, Q, None])
                world.upsert(draft(n, version, project, rng.choice("19"), basis=TimeBasis.EFFECTIVE))
            elif world.facts:
                world.delete(rng.choice(sorted(world.facts)))
            if rng.random() < 0.1:
                scope = rng.choice(list(SCOPES.values()))
                snapshot = world.scope_snapshot(scope)
                if snapshot:
                    snapshot.pop(rng.choice(sorted(snapshot)))
                world.reconcile(scope, f"synthetic:rec:{step}", snapshot)
        except LedgerIntegrityError:
            continue


@pytest.mark.parametrize("seed", range(5))
def test_drained_projection_equals_the_ledger(tmp_path, seed):
    world = World(tmp_path / "l.db")
    sink = InMemoryGraphSink()
    worker = ProjectionWorker(world.m, sink, batch=7)
    worker.rebuild(world.ledger)
    rng = random.Random(seed)
    for _ in range(3):
        churn(world, rng, steps=15)
        worker.drain()
        assert sink.versions == ledger_versions(world.ledger)


def test_redelivery_is_idempotent(tmp_path):
    world = World(tmp_path / "l.db")
    sink = InMemoryGraphSink()
    worker = ProjectionWorker(world.m, sink)
    worker.rebuild(world.ledger)
    churn(world, random.Random(9))
    messages = world.m.outbox_fetch("graph", 10_000)
    worker.drain()
    from tide.projection import apply_message
    for message in messages:  # at-least-once: everything delivered a second time
        apply_message(sink, message)
    assert sink.versions == ledger_versions(world.ledger)


class FlakySink(InMemoryGraphSink):
    def __init__(self, failures):
        super().__init__()
        self.failures = failures

    def upsert_version(self, tenant, row):
        if self.failures > 0:
            self.failures -= 1
            raise ConnectionError("graph unavailable")
        super().upsert_version(tenant, row)


def test_retryable_failure_stops_the_batch_and_preserves_order(tmp_path):
    world = World(tmp_path / "l.db")
    sink = FlakySink(failures=0)
    worker = ProjectionWorker(world.m, sink, max_attempts=5)
    worker.rebuild(world.ledger)
    world.upsert(draft(1, 1, P))
    world.upsert(draft(1, 2, P, status="9"))
    sink.failures = 2
    before = world.m.projection_state("graph")["last_seq"]
    report = worker.run_once()
    assert report.retrying and report.applied == 0
    assert world.m.projection_state("graph")["last_seq"] == before   # nothing after the failure was applied
    worker.run_once()
    assert worker.drain() >= 0
    assert sink.versions == ledger_versions(world.ledger) and not worker.degraded


def test_dead_letter_degrades_until_rebuild(tmp_path):
    world = World(tmp_path / "l.db")
    sink = FlakySink(failures=0)
    worker = ProjectionWorker(world.m, sink, max_attempts=2)
    worker.rebuild(world.ledger)
    world.upsert(draft(1, 1, P))
    world.upsert(draft(2, 2, Q))
    sink.failures = 2
    worker.run_once()
    report = worker.run_once()
    assert report.dead_lettered and report.degraded
    assert sink.versions != ledger_versions(world.ledger)            # a skipped change leaves it wrong ...
    worker.rebuild(world.ledger)
    assert sink.versions == ledger_versions(world.ledger) and not worker.degraded   # ... until rebuilt


def test_close_without_the_version_demands_a_rebuild():
    with pytest.raises(ProjectionError):
        InMemoryGraphSink().close_version("t", "f", "1", 3)


# ---------------------------------------------------------------- Neo4j sink against a recording driver

class RecordingDriver:
    def __init__(self, matched=1):
        self.transactions, self.matched = [], matched

    def session(self, database=None):
        driver = self

        class Session:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def execute_write(self, work):
                statements = []

                class Tx:
                    def run(self, query, **params):
                        statements.append((query, params))

                        class Result:
                            def data(self_inner):
                                return [{"matched": driver.matched}] if "count(v)" in query else []
                        return Result()

                result = work(Tx())
                driver.transactions.append(statements)
                return result
        return Session()


def test_neo4j_sink_writes_version_and_edge_in_one_transaction(tmp_path):
    world = World(tmp_path / "l.db")
    world.upsert(draft(1, 1, P))
    world.upsert(draft(2, 2, None))
    driver = RecordingDriver()
    sink = Neo4jGraphSink(driver)
    for row in ledger_versions(world.ledger).values():
        sink.upsert_version("synthetic:tenant", row)
    shapes = sorted(tuple(q for q, _ in tx) for tx in driver.transactions)
    assert shapes == [(UPSERT_VERSION,), (UPSERT_VERSION, UPSERT_EDGE)]   # project-less issue has no edge
    params = driver.transactions[0][0][1]
    assert {"tenant", "fact_id", "version", "tx_from", "tx_to", "valid_from", "time_basis", "k1", "k2"} <= set(params)
    assert all("$" in q for tx in driver.transactions for q, _ in tx)    # parameterized, never interpolated


def test_neo4j_sink_close_of_unknown_version_raises():
    with pytest.raises(ProjectionError):
        Neo4jGraphSink(RecordingDriver(matched=0)).close_version("t", "f", "1", 3)
    Neo4jGraphSink(RecordingDriver(matched=1)).close_version("t", "f", "1", 3)


def test_restore_forces_a_rebuild_before_projecting_again(tmp_path):
    from tide.ops import backup, restore
    from tide.store import Ledger
    from tide.maintenance import Maintenance

    world = World(tmp_path / "l.db")
    sink = InMemoryGraphSink()
    worker = ProjectionWorker(world.m, sink)
    worker.rebuild(world.ledger)
    world.upsert(draft(1, 1, P))
    backup(world.ledger, tmp_path / "b.db")
    world.upsert(draft(2, 2, Q))                       # lost by the restore below
    worker.drain()
    restore(tmp_path / "b.db", tmp_path / "r.db")
    restored = Ledger(tmp_path / "r.db")
    after = ProjectionWorker(Maintenance(restored), sink)
    assert after.degraded and after.run_once().applied == 0      # refuses to mix timelines
    after.rebuild(restored)
    assert not after.degraded and sink.versions == ledger_versions(restored)
