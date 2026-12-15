"""Requirement F: A1 evidence compatibility with A2 storage, against the only A1 evidence that exists.

Production A1 does not exist (closure handoff: "No production compiler or media provider present";
Alen owns it). There are no production A1 fixtures to load. The nearest real artifact is Alen's oracle
REFERENCE draft compiler (D3, ``tide_oracle.compiler``), which emits the agreed EvidenceBundleDraft
shape. This test runs it in an isolated ``python -I`` subprocess (no oracle code is imported here or by
``tide``), maps each bundle onto A2's ``EvidenceDraft`` field by field, installs it under the fence of
the exported read and checks invalidation. It is a shape and storage check, not production evidence.

Known incompatibilities (documented in docs/phase2-closure-arnold.md, F):
* coverage_ref.required_partitions is null in packet v1 (oracle E-5); A2 takes the partitions from its
  own certification report of the same read instead;
* source dependencies have no A2 index yet (records, guards and coverage do);
* the canonical key is the oracle's C-14 draft; A2 keys evidence by an opaque string (C-14 pending).
"""

import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from oracle_packets import packet
from test_maintenance_a2 import AT, P, Q, T, World, draft
from tide.dependencies import LogicalGuard
from tide.issue_model import CountOpenHighPriorityQuery, OpenHighPriorityQuery
from tide.maintenance import EvidenceDraft
from tide.model import FactReference, SnapshotPoint
from tide.store import SqliteIssueSnapshotReader

PROBE = Path(__file__).with_name("oracle_evidence_probe.py")
ORACLE = Path(__file__).resolve().parents[2] / "tide-oracle"
pytestmark = pytest.mark.skipif(not (ORACLE / "tide_oracle").is_dir(), reason="oracle subtree not present")


def reference_compile(documents):
    return json.loads(subprocess.check_output([sys.executable, "-I", str(PROBE)], input=json.dumps(documents),
                                              text=True, timeout=120))


def to_draft(bundle, shape, coverage, key):
    """Field-by-field mapping of the reference EvidenceBundleDraft onto A2's EvidenceDraft."""
    assert bundle["status"] == "exact" and {**bundle["payload"], "status": "exact"} == shape
    witnesses = tuple((str(i), f"{i}.{j}", FactReference(a["fact"]["tenant"], a["fact"]["fact_id"], a["fact"]["version"]))
                      for i, row in enumerate(bundle["rows"]) for j, witness in enumerate(row["witnesses"])
                      for a in witness)
    records = tuple(FactReference(r["tenant"], r["fact_id"], r["version"]) for r in bundle["dependencies"]["records"])
    assert {g["tenant"] for g in bundle["guards"]} == {T}                  # A2 binds the tenant outside the guard
    guards = tuple(LogicalGuard(g["relation"], g["key_kind"], g["value"]) for g in bundle["guards"])
    expires = bundle["expiry"]["expires_at"]
    return EvidenceDraft(T, key, shape, witnesses, records, guards, bundle["epochs"]["compile"], coverage=coverage,
                         expires_at=None if expires is None else datetime.fromisoformat(expires.replace("Z", "+00:00")))


@pytest.fixture
def world(tmp_path):
    w = World(tmp_path / "ledger.db")
    w.upsert(draft(1, 1, P))
    w.upsert(draft(2, 2, P, priority="300"))
    w.upsert(draft(3, 3, P, status="9"))
    w.upsert(draft(4, 4, Q))
    yield w
    w.ledger.close()


def test_reference_bundles_install_into_a2_and_invalidate(world):
    queries = {"list": OpenHighPriorityQuery(P), "count": CountOpenHighPriorityQuery(P)}
    exported = {name: packet(world, query, packet_id=f"compat-{name}") for name, query in queries.items()}
    compiled = reference_compile([document for document, *_ in exported.values()])
    for name, query in queries.items():
        document, snapshot, fence, _ = exported[name]
        evidence = compiled[f"compat-{name}"]
        assert (evidence["status"], evidence["evidence_completeness"]) == ("exact", "complete")
        assert evidence["bundle"]["coverage_ref"]["required_partitions"] is None   # packet v1 limitation (E-5)
        shape = world.evaluate(query)[0]
        reports = SqliteIssueSnapshotReader(world.ledger).certification(
            tenant=T, query=query, point=SnapshotPoint(AT, document["known_epoch"]))
        coverage = tuple(partition for report in reports for partition in report.frontier)
        draft_ = to_draft(evidence["bundle"], shape, coverage, f"reference:{name}")
        assert {w[2] for w in draft_.witnesses} <= set(draft_.record_dependencies)
        assert world.m.install(fence, draft_) == "installed"
        assert world.m.reusable(T, f"reference:{name}").result == shape
    world.upsert(draft(1, 9, P, status="9"))                               # a witnessed fact changes
    assert world.state("reference:list") == world.state("reference:count") == "DIRTY"


def test_reference_abstention_has_no_bundle_to_install(world):
    world.m.coverage_lost(T, "jira:demo", "project-100", "lost")
    document, *_ = packet(world, CountOpenHighPriorityQuery(P), packet_id="compat-abstain")
    assert document["complete"] is False
    evidence = reference_compile([document])["compat-abstain"]
    assert evidence["bundle"] is None and evidence["status"] != "exact"
