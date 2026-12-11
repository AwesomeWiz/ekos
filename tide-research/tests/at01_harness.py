"""AT01 test driver. Adapters receive neutral inputs, and hand labels stay in the comparator."""

import json
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from issue_examples import FIXTURES, LIST_COUNT, RESOLVERS, load_fact, result_shape
from tide.evaluator import EvaluationFailure, ReadPolicy, evaluate
from tide.issue_model import EntityId, IssuePriority, IssueRelation, IssueStatus
from tide.issue_snapshot import IssueSnapshot, WorkflowMapping
from tide.model import (
    AuthorizationContext, FactReference, FactVersion, Ownership, Principal, Snapshot, SnapshotPoint,
    SourceReference, TimeBasis,
)
from tide.templates import bind_query


Packet = dict
Store = Callable[[Packet], Snapshot | IssueSnapshot | EvaluationFailure]
Policy = Callable[[Packet], tuple[AuthorizationContext, ReadPolicy] | EvaluationFailure]


@dataclass(frozen=True)
class Checkpoint:
    packet: Packet
    expected: dict

    @property
    def id(self) -> str:
        return self.packet["id"]

    def input(self) -> Packet:
        # The reader, policy and oracle each receive an independent JSON input with no hand labels.
        return json.loads(json.dumps(self.packet))


def _load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _mapping_input(fixture: dict, query: dict) -> dict | None:
    if query["template"] not in {"open_high_priority", "count_open_high_priority"}:
        return None
    scope = query["params"]["project_id"]
    system, instance, *_ = scope.split(":")
    revision = f"synthetic:{system}-{instance}@1"
    manifest = fixture["mapping_revisions"][revision]
    return {
        "scope": scope,
        "revision": revision,
        "status": manifest["status"],
        "priority": manifest.get("priority", manifest.get("priority_by_scope", {}).get(scope, {})),
    }


def _checkpoints(name: str, fixture: dict):
    legacy_owner = "query" in fixture
    queries = {fixture["query"]["template"]: fixture["query"]} if legacy_owner else fixture["queries"]
    for case in fixture["cases"]:
        for template in case.get("templates", queries):
            query = {**queries[template], "params": case.get("params", queries[template]["params"])}
            head = case.get("committed_epoch", fixture["committed_epoch"])
            packet = {
                "schema_version": 1,
                "id": f"{name}/{case['id']}/{template}",
                "tenant": fixture["tenant"],
                "principal_id": fixture["principal_id"],
                "snapshot_label": f"{fixture['snapshot_id']}@{head}",
                "query": query,
                "valid_at": case["valid_at"],
                "known_epoch": case["known_epoch"],
                "committed_epoch": head,
                "policy_epoch": case["policy_epoch"],
                "policy": fixture["policies"].get(str(case["policy_epoch"])),
                "complete": case.get("complete", True),
                "facts": [{"tenant": fixture["tenant"], **fact} for fact in fixture["facts"]],
                "extra_facts": case.get("extra_facts", []),
                "events": [event for event in fixture.get("events", []) if event["epoch"] <= head],
                "mapping": _mapping_input(fixture, query),
            }
            yield Checkpoint(packet, case["expected"] if legacy_owner else case["expected"][template])


def checkpoints() -> tuple[Checkpoint, ...]:
    corpora = {
        "ownership": _load("ownership-v1.json"),
        "membership": LIST_COUNT,
        "resolvers": RESOLVERS,
        **_load("at01-replay-v1.json")["corpora"],
    }
    cases = tuple(case for name, fixture in corpora.items() for case in _checkpoints(name, fixture))
    assert len({case.id for case in cases}) == len(cases), "Duplicate AT01 checkpoint ID"
    return cases


def _point(packet: Packet) -> SnapshotPoint:
    return SnapshotPoint(datetime.fromisoformat(packet["valid_at"]), packet["known_epoch"])


def _principal(packet: Packet) -> Principal:
    return Principal(packet["tenant"], packet["principal_id"])


def _mapping(packet: Packet) -> WorkflowMapping | None:
    data = packet["mapping"]
    if data is None:
        return None
    return WorkflowMapping(
        EntityId.parse(packet["tenant"], data["scope"]), data["revision"],
        {key: IssueStatus(value) for key, value in data["status"].items()},
        {key: IssuePriority(value) for key, value in data["priority"].items()},
    )


def _ownership_fact(record: dict) -> FactVersion:
    return FactVersion(
        FactReference(record["tenant"], record["fact_id"], record["version"]), Ownership(**record["fields"]),
        datetime.fromisoformat(record["valid_from"]),
        None if record["valid_to"] is None else datetime.fromisoformat(record["valid_to"]),
        record["tx_from"], record["tx_to"], record["resource_id"], SourceReference(**record["source"]),
        TimeBasis(record["time_basis"]), additional_resources=tuple(record.get("additional_resources", ())),
        additional_sources=tuple(SourceReference(**source) for source in record.get("additional_sources", ())),
    )


def _fixture_images(packet: Packet) -> list[dict]:
    """Project fixture-supplied version images, without deriving production lifecycle events."""
    if not packet["events"]:
        return packet["facts"] + packet["extra_facts"]

    def identity(fact):
        return fact["tenant"], fact["fact_id"], fact["version"]

    images = {identity(fact): fact for fact in packet["facts"]}
    last = -1
    for event in packet["events"]:
        epoch = event["epoch"]
        assert last < epoch <= packet["committed_epoch"], "Invalid AT01 event sequence"
        last = epoch
        for fact in event["version_images"]:
            images[identity(fact)] = fact
    return list(images.values()) + packet["extra_facts"]


def synthetic_store(packet: Packet) -> Snapshot | IssueSnapshot:
    query = bind_query(packet["query"])
    identity = {"snapshot_id": packet["snapshot_label"], "committed_epoch": packet["committed_epoch"]}
    facts = _fixture_images(packet)
    if query.template == "service_owners":
        return Snapshot(packet["tenant"], query, _point(packet), packet["complete"],
                        tuple(map(_ownership_fact, facts)), **identity)
    required = frozenset(IssueRelation) if query.template == "issue_resolvers" else frozenset({IssueRelation.ISSUE})
    return IssueSnapshot(packet["tenant"], query, _point(packet), required if packet["complete"] else frozenset(),
                         tuple(map(load_fact, facts)), **identity, mapping=_mapping(packet))


def synthetic_policy(packet: Packet) -> tuple[AuthorizationContext, ReadPolicy] | EvaluationFailure:
    rules = packet["policy"]
    if rules is None:
        return EvaluationFailure("unavailable")
    context = AuthorizationContext(_principal(packet), packet["policy_epoch"])
    grants = set(rules["read_grants"])
    denies = set(rules["read_denies"])

    def read_policy(requested, resource):
        if requested != context:
            raise RuntimeError("Requested policy pin differs from the fixture view")
        return resource in grants and resource not in denies

    return context, read_policy


def _compare(actual: dict, expected: dict, case_id: str, source: str) -> None:
    # Canonical JSON distinguishes bool and int, unlike Python's nested equality.
    assert json.dumps(actual, sort_keys=True) == json.dumps(expected, sort_keys=True), (
        f"{case_id}: {source} differs\nactual={actual!r}\nexpected={expected!r}"
    )


def run_checkpoint(case: Checkpoint, *, store: Store, policy: Policy) -> dict:
    packet = case.packet
    query = bind_query(packet["query"])
    point = _point(packet)
    pin = policy(case.input())
    context = None
    if isinstance(pin, EvaluationFailure):
        result = pin
    else:
        auth, can_read = pin
        assert auth == AuthorizationContext(_principal(packet), packet["policy_epoch"]), f"{case.id}: wrong policy pin"
        snapshot = store(case.input())
        if isinstance(snapshot, EvaluationFailure):
            result = snapshot
        else:
            assert (snapshot.tenant, snapshot.covered_query, snapshot.point, snapshot.committed_epoch) == (
                packet["tenant"], query, point, packet["committed_epoch"]
            ), f"{case.id}: store returned a different checkpoint"
            if isinstance(snapshot, Snapshot):
                covered = snapshot.complete
            else:
                required = frozenset(IssueRelation) if query.template == "issue_resolvers" else {IssueRelation.ISSUE}
                covered = required.issubset(snapshot.covered_relations)
            assert covered == packet["complete"], f"{case.id}: coverage certificate differs"
            mapping = _mapping(packet)
            requested_mapping = mapping.identity if mapping is not None else None
            result = evaluate(query, snapshot, auth, can_read, requested_point=point, requested_mapping=requested_mapping)
            if result.status == "exact":
                assert (result.query, result.point, result.authorization, result.snapshot_id) == (
                    query, point, auth, snapshot.snapshot_id
                ), f"{case.id}: exact evidence stamped with a different context"
                assert getattr(result, "mapping", None) == requested_mapping, f"{case.id}: wrong mapping stamp"
                context = {"tenant": auth.principal.tenant, "principal_id": auth.principal.principal_id,
                           "valid_at": point.valid_at.isoformat(), "known_epoch": point.known_epoch,
                           "policy_epoch": auth.policy_epoch, "snapshot_label": packet["snapshot_label"],
                           "mapping": None if requested_mapping is None else {
                               "revision": requested_mapping.revision, "digest": requested_mapping.digest,
                           }}
    actual = result_shape(result)
    _compare(actual, case.expected, case.id, "B0 versus hand label")
    return {"result": actual, "context": context}


def compare_oracle(cases: tuple[Checkpoint, ...], b0: dict[str, dict], script: Path) -> None:
    """Run a separately supplied standalone oracle in an isolated Python process."""
    completed = subprocess.run([sys.executable, "-I", str(script.resolve(strict=True))],
                               input=json.dumps([case.input() for case in cases]),
                               capture_output=True, text=True, encoding="utf-8", timeout=90, check=False)
    assert completed.returncode == 0, f"Oracle subprocess failed with exit status {completed.returncode}"
    expected = json.loads(completed.stdout)
    assert isinstance(expected, dict) and expected.keys() == b0.keys(), "Oracle returned different checkpoint IDs"
    for case in cases:
        _compare(b0[case.id], expected[case.id], case.id, "B0 versus independent oracle")
