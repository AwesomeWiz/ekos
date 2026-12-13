"""Provisional disagreement characterization, deliberately outside the frozen checkpoint set."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
from threading import Event

import pytest

from at01_harness import _point, checkpoints
from at01_policy_adapter import acquire
from at01_store_adapter import real_store
from issue_examples import result_shape
from test_maintenance_a2 import World, T, P, Q, draft, sound_guards
from tide.dependencies import LogicalGuard
from tide.evaluator import evaluate
from tide.issue_model import OpenHighPriorityQuery
from tide.maintenance import EvidenceDraft
from tide.model import EvaluationFailure, TimeBasis
from tide.templates import bind_query


def compare(packet):
    snapshot = real_store(packet)
    pin = acquire(packet)
    if isinstance(pin, EvaluationFailure):
        return result_shape(pin)
    if isinstance(snapshot, EvaluationFailure):
        return result_shape(snapshot)
    context, read = pin
    return result_shape(evaluate(bind_query(packet["query"]), snapshot, context, read,
                                 requested_point=_point(packet), requested_mapping=snapshot.mapping.identity))


@pytest.mark.parametrize("scenario,status,proofs", [
    ("effective", "exact", 1), ("alternative", "exact", 2), ("observed", "insufficient_data", 0),
    ("observed-plus-effective-q", "insufficient_data", 0), ("two-observed", "insufficient_data", 0),
    ("hidden-observation", "exact", 1), ("unscoped", "insufficient_data", 0),
    ("effective-q", "exact", 1), ("hidden-q", "exact", 1), ("empty", "exact", 0),
    ("coverage-outage", "unavailable", 0),
])
def test_membership_v1(scenario, status, proofs):
    packets = []
    for case in checkpoints():
        if "two-assertions-and-duplicate-delivery" not in case.id:
            continue
        packet = case.input()
        packet["id"] = "team-v1/" + scenario + "/" + packet["query"]["template"]
        a, b = packet["facts"][1], packet["facts"][5]
        packet["facts"] = [a, b]
        if scenario in ("effective", "observed"):
            packet["facts"] = [a]
        if scenario == "empty":
            packet["facts"] = []
        if scenario.startswith("observed") or scenario == "two-observed":
            a["time_basis"] = "observed"
        if scenario in ("two-observed", "hidden-observation"):
            b["time_basis"] = "observed"
        if scenario.endswith("-q") or scenario in ("two-observed", "hidden-observation"):
            b["fields"]["project_id"] = "jira:demo:project:200"
        if scenario == "unscoped":
            b["fields"]["project_id"] = None
        if scenario.startswith("hidden"):
            packet["policy"]["read_denies"].append(b["source"]["resource_id"])
        if scenario == "coverage-outage":
            packet.update(complete=False, policy=None)
        packets.append(packet)
    assert len(packets) == 2
    script = Path(__file__).resolve().parents[2] / "tide-oracle/oracle_main.py"
    oracle = json.loads(subprocess.check_output([sys.executable, "-I", str(script)],
                        input=json.dumps(packets), text=True, timeout=30))
    membership = []
    for packet in packets:
        actual = compare(packet)
        independent = oracle[packet["id"]]["result"]
        assert actual["status"] == status
        if scenario == "effective-q":
            # Deliberate specification split, never count this as semantic agreement.
            assert independent == {"status": "insufficient_data"}
        else:
            assert independent == actual
        if status == "exact":
            rows = actual.get("rows", actual.get("evidence"))
            assert len(rows) == actual.get("visible_count", int(bool(proofs)))
            assert sum(len(row["witnesses"]) for row in rows) == proofs
            membership.append(rows)
    if membership:
        assert membership[0] == membership[1]


@pytest.mark.parametrize("basis", [TimeBasis.EFFECTIVE, TimeBasis.OBSERVED])
def test_empty_install_races_and_basis_changes(tmp_path, basis):
    world = World(tmp_path / "events.db")
    query = OpenHighPriorityQuery(P)
    result, view, stamp = world.evaluate(query)
    guards = sound_guards(query, view) + (LogicalGuard("issue", "*", "*"),)
    empty = EvidenceDraft(T, "k", result, (), (), guards, stamp.data_epoch)
    ready, resume = Event(), Event()

    def install():
        ready.set()
        assert resume.wait(10)
        return world.m.install(stamp, empty)

    with ThreadPoolExecutor() as pool:
        pending = pool.submit(install)
        assert ready.wait(10)
        world.upsert(draft(1, 1, P, basis=basis))
        resume.set()
        assert pending.result(timeout=10) == "stale"
    other = TimeBasis.OBSERVED if basis == TimeBasis.EFFECTIVE else TimeBasis.EFFECTIVE
    world.guards = lambda *_: guards
    if basis == TimeBasis.EFFECTIVE:
        assert world.compile("k", query)[0] == "installed"
    world.upsert(draft(1, 2, P, basis=other))
    assert world.m.reusable(T, "k") is None
    assert world.evaluate(query)[0]["status"] == ("exact" if other == TimeBasis.EFFECTIVE else "insufficient_data")
    world.delete("issue-1")
    assert world.evaluate(query)[0] == result
    assert world.compile("k", query)[0] == "installed"
    world.upsert(draft(2, 3, Q))
    assert world.state("k") == "DIRTY" and world.evaluate(query)[0] == result
    world.ledger.close()


def test_guard_registration_is_atomic_with_competing_insert(tmp_path, monkeypatch):
    world = World(tmp_path / "race.db")
    original = world.ledger._connect
    registering, competing = Event(), Event()

    def connect():
        conn = original()

        def trace(sql):
            if sql.startswith("INSERT INTO predicate_guards"):
                registering.set()
                competing.wait(10)
            elif registering.is_set() and sql == "BEGIN IMMEDIATE":
                competing.set()

        conn.set_trace_callback(trace)
        return conn

    monkeypatch.setattr(world.ledger, "_connect", connect)
    query = OpenHighPriorityQuery(P)
    with ThreadPoolExecutor() as pool:
        pending = pool.submit(world.compile, "empty", query)
        assert registering.wait(10)
        writer = pool.submit(world.upsert, draft(7, 1, P))
        assert competing.wait(10)
        assert pending.result(timeout=10)[0] == "installed"
        assert writer.result(timeout=10).status == "applied"
    assert world.state("empty") == "DIRTY"
    assert world.m.reusable(T, "empty") is None
    assert world.evaluate(query)[0]["rows"]
    world.ledger.close()
