"""Lossless persistence codec for the shared fact types (contract C-02).

The ledger stores Abhishikth's typed records; it never defines its own fact types. Every
encoded field round-trips to an equal Python object, which ``tests/test_ledger_store.py``
checks for every relation, value state and optional field.
"""

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone

from .issue_model import (
    Author, CommitWithAuthor, EntityId, Issue, IssueFactVersion, IssuePriority, IssueStatus, IssueValue,
    RecordKind, ResolutionAttribution, Resolves, ValueState,
)
from .model import FactReference, FactVersion, Ownership, SourceReference, TemporalFact, TimeBasis

_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def canonical(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def to_us(instant: datetime | None) -> int | None:
    if instant is None:
        return None
    delta = instant.astimezone(timezone.utc) - _EPOCH
    return (delta.days * 86_400 + delta.seconds) * 1_000_000 + delta.microseconds


def from_us(value: int | None) -> datetime | None:
    if value is None:
        return None
    seconds, micros = divmod(value, 1_000_000)
    return datetime.fromtimestamp(seconds, tz=timezone.utc).replace(microsecond=micros)


def _token(identity: EntityId | None) -> str | None:
    return None if identity is None else identity.token


def _value(item: IssueValue) -> dict:
    data = {"state": item.state.value}
    if item.raw is not None:
        data["raw"] = item.raw
    if item.value is not None:
        data["value"] = item.value.value
    return data


def _unvalue(enum_type, data: dict) -> IssueValue:
    return IssueValue(ValueState(data["state"]), data.get("raw"),
                      enum_type(data["value"]) if "value" in data else None)


@dataclass(frozen=True, slots=True)
class EncodedFields:
    relation: str
    k1: str | None
    k2: str | None
    fields: str


def encode_fields(fields) -> EncodedFields:
    """Relation name, indexed join keys and canonical JSON for one typed payload."""
    if isinstance(fields, Ownership):
        return EncodedFields("ownership", fields.service_id, fields.owner_id,
                             canonical({"service_id": fields.service_id, "owner_id": fields.owner_id}))
    if isinstance(fields, Issue):
        return EncodedFields("issue", fields.issue_id.token, _token(fields.project_id), canonical({
            "issue_id": fields.issue_id.token, "project_id": _token(fields.project_id),
            "record_kind": fields.record_kind.value, "status": _value(fields.status),
            "priority": _value(fields.priority), "mapping_revision": fields.mapping_revision,
        }))
    if isinstance(fields, Resolves):
        return EncodedFields("resolves", fields.issue_id.token, fields.commit_id.token, canonical({
            "issue_id": fields.issue_id.token, "commit_id": fields.commit_id.token,
            "attribution": fields.attribution.value,
        }))
    if isinstance(fields, CommitWithAuthor):
        return EncodedFields("commit_with_author", fields.commit_id.token, _token(fields.author_id),
                             canonical({"commit_id": fields.commit_id.token, "author_id": _token(fields.author_id)}))
    if isinstance(fields, Author):
        return EncodedFields("author", fields.author_id.token, None, canonical({"author_id": fields.author_id.token}))
    raise TypeError(f"Unsupported fact payload {type(fields).__name__}")


def decode_fields(tenant: str, relation: str, encoded: str):
    data = json.loads(encoded)

    def identity(name):
        token = data.get(name)
        return None if token is None else EntityId.parse(tenant, token)

    if relation == "ownership":
        return Ownership(data["service_id"], data["owner_id"])
    if relation == "issue":
        return Issue(identity("issue_id"), identity("project_id"), RecordKind(data["record_kind"]),
                     _unvalue(IssueStatus, data["status"]), _unvalue(IssuePriority, data["priority"]),
                     data["mapping_revision"])
    if relation == "resolves":
        return Resolves(identity("issue_id"), identity("commit_id"), ResolutionAttribution(data["attribution"]))
    if relation == "commit_with_author":
        return CommitWithAuthor(identity("commit_id"), identity("author_id"))
    if relation == "author":
        return Author(identity("author_id"))
    raise ValueError(f"Unknown stored relation {relation!r}")


def _source(source: SourceReference) -> list[str]:
    return [source.source_id, source.version, source.resource_id]


def encode_version(fact: TemporalFact) -> dict:
    """Column values for ``fact_versions``. ``content_hash`` covers everything except ``tx_to``."""
    encoded = encode_fields(fact.fields)
    row = {
        "tenant": fact.key.tenant, "fact_id": fact.key.fact_id, "version": fact.key.version,
        "relation": encoded.relation, "k1": encoded.k1, "k2": encoded.k2, "fields": encoded.fields,
        "valid_from": to_us(fact.valid_from), "valid_to": to_us(fact.valid_to), "tx_from": fact.tx_from,
        "tx_to": fact.tx_to, "resource_id": fact.resource_id, "source_id": fact.source.source_id,
        "source_version": fact.source.version, "source_resource_id": fact.source.resource_id,
        "additional_resources": canonical(list(fact.additional_resources)),
        "additional_sources": canonical([_source(source) for source in fact.additional_sources]),
        "time_basis": fact.time_basis.value,
    }
    row["content_hash"] = hashlib.sha256(
        canonical({key: value for key, value in row.items() if key != "tx_to"}).encode("utf-8")).hexdigest()
    return row


def decode_version(row) -> TemporalFact:
    tenant = row["tenant"]
    fields = decode_fields(tenant, row["relation"], row["fields"])
    fact_type = FactVersion if isinstance(fields, Ownership) else IssueFactVersion
    return fact_type(
        FactReference(tenant, row["fact_id"], row["version"]), fields, from_us(row["valid_from"]),
        from_us(row["valid_to"]), row["tx_from"], row["tx_to"], row["resource_id"],
        SourceReference(row["source_id"], row["source_version"], row["source_resource_id"]),
        TimeBasis(row["time_basis"]),
        additional_resources=tuple(json.loads(row["additional_resources"])),
        additional_sources=tuple(SourceReference(*item) for item in json.loads(row["additional_sources"])),
    )
