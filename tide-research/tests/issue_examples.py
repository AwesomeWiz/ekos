"""Synthetic readers and result projection for the frozen issue examples."""

import json
from datetime import datetime
from pathlib import Path

from tide.evaluator import EvaluationFailure, ExactResult, evaluate
from tide.issue_evaluator import IssueCountResult, IssueListResult
from tide.issue_model import (
    Author, CommitWithAuthor, EntityId, Issue, IssueFactVersion, IssuePriority, IssueRelation,
    IssueResolversQuery, IssueStatus, IssueValue, RecordKind, ResolutionAttribution, Resolves, ValueState,
)
from tide.issue_snapshot import IssueSnapshot, WorkflowMapping
from tide.model import AuthorizationContext, FactReference, Principal, SnapshotPoint, SourceReference, TimeBasis
from tide.templates import bind_query


FIXTURES = Path(__file__).parent / "fixtures"
LIST_COUNT = json.loads((FIXTURES / "issues-list-count-proposed-v1.json").read_text(encoding="utf-8"))
RESOLVERS = json.loads((FIXTURES / "issues-resolvers-proposed-v1.json").read_text(encoding="utf-8"))


def _value(enum_type, data):
    if data is None:
        return IssueValue(ValueState.MISSING)
    return IssueValue(ValueState(data["state"]), data.get("raw"),
                      enum_type(data["value"]) if "value" in data else None)


def load_fact(record):
    tenant = record["tenant"]
    fields = record["fields"]

    def identity(name):
        token = fields.get(name)
        return None if token is None else EntityId.parse(tenant, token)

    match record["relation"]:
        case "issue":
            payload = Issue(identity("issue_id"), identity("project_id"), RecordKind(fields.get("record_kind", "ISSUE")),
                            _value(IssueStatus, fields.get("status")), _value(IssuePriority, fields.get("priority")),
                            fields.get("mapping_revision"))
        case "resolves":
            # These hand-labeled normalized facts stand for verified input from Arnold's future adapter.
            issue_id = identity("issue_id")
            attribution = (ResolutionAttribution.GITHUB_CLOSED_COMMIT if issue_id.source.system == "github"
                           else ResolutionAttribution.ATTESTED_COMMIT_RESOLUTION)
            payload = Resolves(issue_id, identity("commit_id"), attribution)
        case "commit_with_author":
            payload = CommitWithAuthor(identity("commit_id"), identity("author_id"))
        case "author":
            payload = Author(identity("author_id"))
        case other:
            raise ValueError(f"Unsupported synthetic fixture relation {other!r}")

    return IssueFactVersion(
        FactReference(tenant, record["fact_id"], record["version"]), payload,
        datetime.fromisoformat(record["valid_from"]),
        datetime.fromisoformat(record["valid_to"]) if record["valid_to"] is not None else None,
        record["tx_from"], record["tx_to"], record["resource_id"], SourceReference(**record["source"]),
        TimeBasis(record["time_basis"]),
        additional_resources=tuple(record.get("additional_resources", ())),
        additional_sources=tuple(SourceReference(**source) for source in record.get("additional_sources", ())),
    )


def supplied_snapshot(fixture, case, template):
    payload = fixture["queries"][template]
    query = bind_query({**payload, "params": case.get("params", payload["params"])})
    tenant = fixture["tenant"]
    point = SnapshotPoint(datetime.fromisoformat(case["valid_at"]), case["known_epoch"])
    mapping = None
    if isinstance(query, IssueResolversQuery):
        relations = frozenset(IssueRelation)
    else:
        scope = query.scope_for(tenant)
        revision = f"synthetic:{scope.source.system}-{scope.source.instance_id}@1"
        manifest = fixture["mapping_revisions"][revision]
        priority = manifest.get("priority", manifest.get("priority_by_scope", {}).get(scope.token, {}))
        mapping = WorkflowMapping(scope, revision, {key: IssueStatus(value) for key, value in manifest["status"].items()},
                                  {key: IssuePriority(value) for key, value in priority.items()})
        relations = frozenset({IssueRelation.ISSUE})

    return IssueSnapshot(tenant, query, point, relations if case.get("complete", True) else frozenset(),
                         tuple(map(load_fact, fixture["facts"] + case.get("extra_facts", []))),
                         snapshot_id=fixture["snapshot_id"], committed_epoch=fixture["committed_epoch"], mapping=mapping)


def read_policy(fixture, context, resource):
    if context.principal != Principal(fixture["tenant"], fixture["principal_id"]):
        return False
    rules = fixture["policies"][str(context.policy_epoch)]
    return resource in rules["read_grants"] and resource not in rules["read_denies"]


def evaluate_example(fixture, case, template):
    snapshot = supplied_snapshot(fixture, case, template)
    auth = AuthorizationContext(Principal(fixture["tenant"], fixture["principal_id"]), case["policy_epoch"])
    pin = snapshot.mapping.identity if snapshot.mapping is not None else None
    return evaluate(snapshot.covered_query, snapshot, auth, lambda *args: read_policy(fixture, *args),
                    requested_point=snapshot.point, requested_mapping=pin)


def _ref(witness):
    reference = [witness.fact.tenant, witness.fact.fact_id, witness.fact.version, witness.source.source_id,
                 witness.source.version]
    if witness.additional_sources:
        reference.append([[source.source_id, source.version] for source in witness.additional_sources])
    return reference


def result_shape(result):
    if isinstance(result, EvaluationFailure):
        return {"status": result.status}
    if isinstance(result, ExactResult):
        return {"status": result.status, "rows": [
            {"owner_id": row.owner_id, "witnesses": [_ref(w) for w in row.witnesses]} for row in result.rows
        ]}
    if isinstance(result, (IssueListResult, IssueCountResult)):
        rows = result.rows if isinstance(result, IssueListResult) else result.evidence
        evidence = [{"issue_id": row.issue_id.token, "witnesses": [[_ref(w)] for w in row.witnesses]} for row in rows]
        if isinstance(result, IssueCountResult):
            return {"status": result.status, "visible_count": result.visible_count, "evidence": evidence}
        return {"status": result.status, "rows": evidence}

    return {"status": result.status, "rows": [
        {"commit_id": row.commit_id.token, "author_id": row.author_id.token,
         "witnesses": [[_ref(w) for w in path] for path in row.witnesses]} for row in result.rows
    ]}
