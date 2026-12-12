"""Strict parsing of AT01 packet v1 into typed, immutable oracle records.

The packet layout is the one produced by the AT01 harness's checkpoint builder on
``origin/abhishikth-phase-2`` (approved by Abhishikth as the provisional C-08
interchange). Parsing is strict: unknown keys, wrong JSON types (including
booleans where integers are required) and malformed identities are rejected with
an `OracleInputError` that names the offending path.

Parsing validates *shape and identity grammar only*. It deliberately makes no
semantic judgement (visibility, coverage, membership); those belong to the
evaluation modules so that abstention decisions stay explicit.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from . import PACKET_SCHEMA_VERSION
from .errors import OracleInputError, QueryBindingError
from .identity import EntityToken, Principal, require_identifier
from .temporal import Point, TxInterval, ValidInterval, parse_instant, require_epoch
from .templates import TEMPLATES

PACKET_KEYS = frozenset({
    "schema_version", "id", "tenant", "principal_id", "snapshot_label", "query", "valid_at",
    "known_epoch", "committed_epoch", "policy_epoch", "policy", "complete", "facts", "extra_facts",
    "events", "mapping",
})
FACT_REQUIRED = frozenset({
    "tenant", "fact_id", "version", "relation", "fields", "time_basis", "valid_from", "valid_to",
    "tx_from", "tx_to", "resource_id", "source",
})
FACT_OPTIONAL = frozenset({"additional_resources", "additional_sources"})
SOURCE_KEYS = frozenset({"source_id", "version", "resource_id"})
RELATIONS = ("ownership", "issue", "resolves", "commit_with_author", "author")
TIME_BASES = frozenset({"effective", "observed"})
VALUE_STATES = frozenset({"known", "missing", "unknown", "unmapped", "unsupported"})
RECORD_KINDS = frozenset({"ISSUE", "PULL_REQUEST"})


# --------------------------------------------------------------------------- helpers

def _object(value: object, path: str, required: frozenset[str], optional: frozenset[str] = frozenset()) -> Mapping:
    if not isinstance(value, Mapping):
        raise OracleInputError(path, "expected a JSON object")
    keys = set(value)
    missing = required - keys
    if missing:
        raise OracleInputError(path, f"missing required key(s): {', '.join(sorted(missing))}")
    unknown = keys - required - optional
    if unknown:
        raise OracleInputError(path, f"unknown key(s): {', '.join(sorted(unknown))}")
    return value


def _array(value: object, path: str) -> list:
    if not isinstance(value, list):
        raise OracleInputError(path, "expected a JSON array")
    return value


def _bool(value: object, path: str) -> bool:
    if type(value) is not bool:
        raise OracleInputError(path, "expected a JSON boolean")
    return value


def _choice(value: object, path: str, allowed: frozenset[str] | tuple[str, ...]) -> str:
    if type(value) is not str or value not in allowed:
        raise OracleInputError(path, f"expected one of {', '.join(sorted(allowed))}")
    return value


# --------------------------------------------------------------------------- records

@dataclass(frozen=True, slots=True)
class SourceVersion:
    source_id: str
    version: str
    resource_id: str

    @property
    def sort_key(self) -> tuple[str, str, str]:
        return self.source_id, self.version, self.resource_id


@dataclass(frozen=True, slots=True)
class ValueObservation:
    """A source-asserted status or priority value with an explicit resolution state."""

    state: str
    raw: str | None = None
    value: str | None = None


MISSING_VALUE = ValueObservation("missing")


@dataclass(frozen=True, slots=True)
class OwnershipFields:
    service_id: str
    owner_id: str


@dataclass(frozen=True, slots=True)
class IssueFields:
    issue: EntityToken
    project: EntityToken | None
    record_kind: str
    status: ValueObservation
    priority: ValueObservation
    mapping_revision: str | None
    issue_type: ValueObservation | None  # carried by fixtures; not used by v1 templates (P-07)


@dataclass(frozen=True, slots=True)
class ResolvesFields:
    issue: EntityToken
    commit: EntityToken


@dataclass(frozen=True, slots=True)
class CommitAuthorFields:
    commit: EntityToken
    author: EntityToken | None


@dataclass(frozen=True, slots=True)
class AuthorFields:
    author: EntityToken


Fields = OwnershipFields | IssueFields | ResolvesFields | CommitAuthorFields | AuthorFields


@dataclass(frozen=True, slots=True)
class FactRecord:
    """One immutable fact version. Equality is full normalized content equality."""

    tenant: str
    fact_id: str
    version: str
    relation: str
    fields: Fields
    time_basis: str
    valid: ValidInterval
    tx: TxInterval
    resource_id: str
    source: SourceVersion
    additional_resources: tuple[str, ...]          # sorted, de-duplicated
    additional_sources: tuple[SourceVersion, ...]  # sorted, de-duplicated, primary source removed

    @property
    def version_key(self) -> tuple[str, str, str]:
        return self.tenant, self.fact_id, self.version

    @property
    def effective(self) -> bool:
        return self.time_basis == "effective"


@dataclass(frozen=True, slots=True)
class Query:
    template: str
    template_version: int
    parameter: str
    value: str
    entity: EntityToken | None  # parsed parameter for scope/issue templates


@dataclass(frozen=True, slots=True)
class PinnedPolicyInput:
    read_grants: frozenset[str]
    read_denies: frozenset[str]


@dataclass(frozen=True, slots=True)
class Event:
    epoch: int
    kind: str
    version_images: tuple[FactRecord, ...]


@dataclass(frozen=True, slots=True)
class WorkflowMappingInput:
    scope: EntityToken
    revision: str
    status: tuple[tuple[str, str], ...]    # (native token, canonical value), sorted by token
    priority: tuple[tuple[str, str], ...]

    def status_map(self) -> dict[str, str]:
        return dict(self.status)

    def priority_map(self) -> dict[str, str]:
        return dict(self.priority)


@dataclass(frozen=True, slots=True)
class Packet:
    schema_version: int
    id: str
    principal: Principal
    snapshot_label: str
    query: Query
    point: Point
    committed_epoch: int
    policy_epoch: int
    policy: PinnedPolicyInput | None
    complete: bool
    facts: tuple[FactRecord, ...]
    extra_facts: tuple[FactRecord, ...]
    events: tuple[Event, ...]
    mapping: WorkflowMappingInput | None

    @property
    def tenant(self) -> str:
        return self.principal.tenant


# --------------------------------------------------------------------------- parsers

def parse_source(value: object, path: str) -> SourceVersion:
    data = _object(value, path, SOURCE_KEYS)
    return SourceVersion(*(require_identifier(data[key], f"{path}.{key}") for key in ("source_id", "version", "resource_id")))


def parse_value(value: object, path: str) -> ValueObservation:
    """Absent or null means the source supplied no value (state ``missing``)."""
    if value is None:
        return MISSING_VALUE
    data = _object(value, path, frozenset({"state"}), frozenset({"raw", "value"}))
    state = _choice(data["state"], f"{path}.state", VALUE_STATES)
    raw = None if data.get("raw") is None else require_identifier(data["raw"], f"{path}.raw")
    canonical = None if data.get("value") is None else require_identifier(data["value"], f"{path}.value")
    if state == "known" and (raw is None or canonical is None):
        raise OracleInputError(path, "a known value requires both a native raw token and a canonical value")
    if state != "known" and canonical is not None:
        raise OracleInputError(path, "an unresolved value cannot carry a canonical classification")
    return ValueObservation(state, raw, canonical)


def _entity(data: Mapping, key: str, path: str, *kinds: str, nullable: bool = False) -> EntityToken | None:
    raw = data.get(key)
    if raw is None:
        if nullable:
            return None
        raise OracleInputError(f"{path}.{key}", "required entity token is missing")
    return EntityToken.parse(raw, f"{path}.{key}").require_kind(f"{path}.{key}", *kinds)


def parse_fields(relation: str, value: object, path: str) -> Fields:
    if relation == "ownership":
        data = _object(value, path, frozenset({"service_id", "owner_id"}))
        return OwnershipFields(require_identifier(data["service_id"], f"{path}.service_id"),
                               require_identifier(data["owner_id"], f"{path}.owner_id"))
    if relation == "issue":
        data = _object(value, path, frozenset({"issue_id"}), frozenset({
            "project_id", "record_kind", "status", "priority", "mapping_revision", "issue_type"}))
        record_kind = _choice(data.get("record_kind", "ISSUE"), f"{path}.record_kind", RECORD_KINDS)
        issue = _entity(data, "issue_id", path, "issue" if record_kind == "ISSUE" else "pull_request")
        project = _entity(data, "project_id", path, "project", "repository", nullable=True)
        revision = data.get("mapping_revision")
        return IssueFields(
            issue, project, record_kind,
            parse_value(data.get("status"), f"{path}.status"),
            parse_value(data.get("priority"), f"{path}.priority"),
            None if revision is None else require_identifier(revision, f"{path}.mapping_revision"),
            None if "issue_type" not in data else parse_value(data["issue_type"], f"{path}.issue_type"),
        )
    if relation == "resolves":
        data = _object(value, path, frozenset({"issue_id", "commit_id"}))
        return ResolvesFields(_entity(data, "issue_id", path, "issue"), _entity(data, "commit_id", path, "commit"))
    if relation == "commit_with_author":
        data = _object(value, path, frozenset({"commit_id"}), frozenset({"author_id"}))
        return CommitAuthorFields(_entity(data, "commit_id", path, "commit"),
                                  _entity(data, "author_id", path, "account", nullable=True))
    if relation == "author":
        data = _object(value, path, frozenset({"author_id"}))
        return AuthorFields(_entity(data, "author_id", path, "account"))
    raise OracleInputError(path, f"unsupported relation {relation!r}")


def parse_fact(value: object, path: str) -> FactRecord:
    data = _object(value, path, FACT_REQUIRED, FACT_OPTIONAL)
    relation = _choice(data["relation"], f"{path}.relation", RELATIONS)
    source = parse_source(data["source"], f"{path}.source")
    resources = tuple(require_identifier(item, f"{path}.additional_resources[{index}]")
                      for index, item in enumerate(_array(data.get("additional_resources", []),
                                                          f"{path}.additional_resources")))
    sources = tuple(parse_source(item, f"{path}.additional_sources[{index}]")
                    for index, item in enumerate(_array(data.get("additional_sources", []),
                                                        f"{path}.additional_sources")))
    return FactRecord(
        tenant=require_identifier(data["tenant"], f"{path}.tenant"),
        fact_id=require_identifier(data["fact_id"], f"{path}.fact_id"),
        version=require_identifier(data["version"], f"{path}.version"),
        relation=relation,
        fields=parse_fields(relation, data["fields"], f"{path}.fields"),
        time_basis=_choice(data["time_basis"], f"{path}.time_basis", TIME_BASES),
        valid=ValidInterval.parse(data["valid_from"], data["valid_to"], path),
        tx=TxInterval.parse(data["tx_from"], data["tx_to"], path),
        resource_id=require_identifier(data["resource_id"], f"{path}.resource_id"),
        source=source,
        additional_resources=tuple(sorted(set(resources))),
        additional_sources=tuple(sorted(set(sources) - {source}, key=lambda item: item.sort_key)),
    )


def bind_query(value: object, path: str) -> Query:
    if not isinstance(value, Mapping) or set(value) != {"template", "template_version", "params"}:
        raise QueryBindingError(path, "invalid_query", "expected exactly template, template_version and params")
    template, version, params = value["template"], value["template_version"], value["params"]
    if type(template) is not str or not template or type(version) is not int or version < 1:
        raise QueryBindingError(path, "invalid_query", "expected a template name and a positive integer version")
    spec = TEMPLATES.get(template)
    if spec is None or spec.version != version:
        raise QueryBindingError(path, "unsupported", "unknown template or template version")
    if not isinstance(params, Mapping) or set(params) != {spec.parameter}:
        raise QueryBindingError(path, "invalid_query", f"expected exactly one parameter {spec.parameter}")
    raw = params[spec.parameter]
    try:
        if spec.parameter_kind == "opaque":
            return Query(template, version, spec.parameter, require_identifier(raw, path), None)
        kinds = ("project", "repository") if spec.parameter_kind == "scope" else ("issue",)
        entity = EntityToken.parse(raw, path).require_kind(path, *kinds)
    except OracleInputError as error:
        raise QueryBindingError(path, "invalid_query", f"{spec.parameter}: {error.message}") from None
    return Query(template, version, spec.parameter, entity.token, entity)


def parse_policy(value: object, path: str) -> PinnedPolicyInput | None:
    """``null`` means no pinned policy view could be obtained (not an empty policy)."""
    if value is None:
        return None
    data = _object(value, path, frozenset({"read_grants", "read_denies"}))
    grants = frozenset(require_identifier(item, f"{path}.read_grants[{i}]")
                       for i, item in enumerate(_array(data["read_grants"], f"{path}.read_grants")))
    denies = frozenset(require_identifier(item, f"{path}.read_denies[{i}]")
                       for i, item in enumerate(_array(data["read_denies"], f"{path}.read_denies")))
    return PinnedPolicyInput(grants, denies)


def parse_mapping(value: object, path: str) -> WorkflowMappingInput | None:
    if value is None:
        return None
    data = _object(value, path, frozenset({"scope", "revision", "status", "priority"}))
    scope = EntityToken.parse(data["scope"], f"{path}.scope").require_kind(f"{path}.scope", "project", "repository")

    def table(name: str) -> tuple[tuple[str, str], ...]:
        entries = data[name]
        if not isinstance(entries, Mapping):
            raise OracleInputError(f"{path}.{name}", "expected a JSON object of native token to canonical value")
        return tuple(sorted((require_identifier(token, f"{path}.{name} key"),
                             require_identifier(canonical, f"{path}.{name}[{token!r}]"))
                            for token, canonical in entries.items()))

    return WorkflowMappingInput(scope, require_identifier(data["revision"], f"{path}.revision"),
                                table("status"), table("priority"))


def parse_events(value: object, path: str, committed_epoch: int) -> tuple[Event, ...]:
    events = []
    previous = -1
    for index, item in enumerate(_array(value, path)):
        where = f"{path}[{index}]"
        data = _object(item, where, frozenset({"epoch", "kind", "version_images"}))
        epoch = require_epoch(data["epoch"], f"{where}.epoch")
        if epoch <= previous:
            raise OracleInputError(f"{where}.epoch", "event epochs must be strictly ascending")
        if epoch > committed_epoch:
            raise OracleInputError(f"{where}.epoch", "event epoch is after the committed head")
        previous = epoch
        images = tuple(parse_fact(image, f"{where}.version_images[{i}]")
                       for i, image in enumerate(_array(data["version_images"], f"{where}.version_images")))
        events.append(Event(epoch, require_identifier(data["kind"], f"{where}.kind"), images))
    return tuple(events)


def parse_packet(value: object, path: str = "packet") -> Packet:
    data = _object(value, path, PACKET_KEYS)
    version = data["schema_version"]
    if type(version) is not int or version != PACKET_SCHEMA_VERSION:
        raise OracleInputError(f"{path}.schema_version", f"unsupported packet schema version (expected {PACKET_SCHEMA_VERSION})")
    committed = require_epoch(data["committed_epoch"], f"{path}.committed_epoch")
    return Packet(
        schema_version=version,
        id=require_identifier(data["id"], f"{path}.id"),
        principal=Principal(require_identifier(data["tenant"], f"{path}.tenant"),
                            require_identifier(data["principal_id"], f"{path}.principal_id")),
        snapshot_label=require_identifier(data["snapshot_label"], f"{path}.snapshot_label"),
        query=bind_query(data["query"], f"{path}.query"),
        point=Point(parse_instant(data["valid_at"], f"{path}.valid_at"),
                    require_epoch(data["known_epoch"], f"{path}.known_epoch")),
        committed_epoch=committed,
        policy_epoch=require_epoch(data["policy_epoch"], f"{path}.policy_epoch"),
        policy=parse_policy(data["policy"], f"{path}.policy"),
        complete=_bool(data["complete"], f"{path}.complete"),
        facts=tuple(parse_fact(item, f"{path}.facts[{i}]") for i, item in enumerate(_array(data["facts"], f"{path}.facts"))),
        extra_facts=tuple(parse_fact(item, f"{path}.extra_facts[{i}]")
                          for i, item in enumerate(_array(data["extra_facts"], f"{path}.extra_facts"))),
        events=parse_events(data["events"], f"{path}.events", committed),
        mapping=parse_mapping(data["mapping"], f"{path}.mapping"),
    )


def parse_packets(value: Any) -> tuple[Packet, ...]:
    """Parse the oracle's stdin document: a JSON array of packets with unique ids."""
    packets = tuple(parse_packet(item, f"packets[{index}]") for index, item in enumerate(_array(value, "packets")))
    seen: set[str] = set()
    for index, packet in enumerate(packets):
        if packet.id in seen:
            raise OracleInputError(f"packets[{index}].id", "duplicate checkpoint id")
        seen.add(packet.id)
    return packets
