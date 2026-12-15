"""Component checks only. World.compile is Arnold's test draft, never production A1."""

import json
from pathlib import Path
import subprocess
import sys

import pytest

from at01_harness import checkpoints, synthetic_store
from at01_policy_adapter import acquire
from issue_examples import result_shape
from test_maintenance_a2 import World, T, P, Q, draft, sound_guards
from tide.dependencies import LogicalGuard
from tide.evaluator import evaluate
from tide.issue_model import CountOpenHighPriorityQuery, OpenHighPriorityQuery
from tide.model import TimeBasis
from tide.ops import backup, restore
from tide.store import Ledger, LedgerIntegrityError
from tide.maintenance import Maintenance
from tide.templates import bind_query


@pytest.mark.parametrize("template", [OpenHighPriorityQuery, CountOpenHighPriorityQuery])
def test_targeted_vs_wildcard(tmp_path, template):
    world = World(tmp_path / "guards.db")
    query = template(P)
    totals = {key: [0, 0, 0] for key in ("three", "four")}
    try:
        for n, project, basis, key in [
            (1, Q, "effective", "a"), (1, P, "effective", "a"),
            (1, P, "effective", "mirror"), (1, Q, "effective", "mirror"),
            (1, Q, "effective", "a"), (2, None, "effective", "b"),
            (2, Q, "effective", "b"), (2, Q, "observed", "b"),
            (2, Q, "effective", "b"), (2, P, "effective", "b"),
            (2, P, "delete", "b"),
        ]:
            before, view, _ = world.evaluate(query)
            eligible = before["status"] == "exact"
            if eligible:
                guards = sound_guards(query, view)
                for name in totals:
                    extra = (LogicalGuard("issue", "*", "*"),) if name == "four" else ()
                    assert world.compile(name, query, guards=lambda *_: guards + extra)[0] == "installed"
            if basis == "delete":
                world.delete(key)
            else:
                world.upsert(draft(n, world.events + 1, project, basis=TimeBasis(basis), fact=key), fact_id=key)
            after = world.evaluate(query)[0]
            if eligible:
                for name, counts in totals.items():
                    hit = world.m.reusable(T, name) is None
                    counts[0] += hit and before != after
                    counts[1] += hit and before == after
                    counts[2] += not hit and before != after
        print(template.template, totals)
        assert totals["three"][2] == totals["four"][2] == 0
        assert totals["three"][0] == totals["four"][0] > 0
        assert totals["three"][1] < totals["four"][1]
    finally:
        world.ledger.close()


def test_restore_rejects_previous_authority_and_recurrence(tmp_path):
    world = World(tmp_path / "source.db")
    try:
        m = world.m
        for i, denied in enumerate([[], ["private"], []], 1):
            assert world.compile("empty", OpenHighPriorityQuery(P))[0] == "installed"
            assert m.reusable(T, "empty") is not None
            assert m.publish_permission_snapshot(T, "source", "scope", denied)["policy_epoch"] == i
            assert m.reusable(T, "empty") is None
        old = m.fence(T)
        path = tmp_path / "backup.db"
        assert backup(world.ledger, path).ok
        target = tmp_path / "restored.db"
        lineage, report = restore(path, target)
        assert report.ok and lineage != old.lineage_id
        with Ledger(target) as restored:
            new = Maintenance(restored)
            assert new.fence(T).policy_epoch == old.policy_epoch
            with pytest.raises(LedgerIntegrityError):
                new.publish_permission_snapshot(T, "source", "scope", [], expected=old, event_id="late")
    finally:
        world.ledger.close()


@pytest.mark.parametrize("failure", ["future", "wrong-mapping"])
def test_p17_uncertified_and_invalid_pin(failure):
    prefix = "ownership/before-correction/" if failure == "future" else "membership/still-open-before-late-close-is-known/"
    packet = next(c.input() for c in checkpoints() if c.id.startswith(prefix))
    packet["complete"] = False
    if failure == "future":
        packet["known_epoch"] = packet["committed_epoch"] + 1
    else:
        packet["mapping"]["scope"] = "jira:demo:project:999"
    view = synthetic_store(packet)
    auth, read = acquire(packet)
    mapping = getattr(view, "mapping", None)
    result = evaluate(bind_query(packet["query"]), view, auth, read, requested_point=view.point,
                      requested_mapping=mapping.identity if mapping else None)
    script = Path(__file__).resolve().parents[2] / "tide-oracle/oracle_main.py"
    oracle = json.loads(subprocess.check_output([sys.executable, "-I", str(script)],
                        input=json.dumps([packet]), text=True, timeout=30))
    assert result_shape(result) == {"status": "insufficient_data"}
    assert oracle[packet["id"]]["result"] == {"status": "unavailable"}
