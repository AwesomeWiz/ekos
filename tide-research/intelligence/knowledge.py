"""Request-local values and proof alternatives. Never an authority or cache."""
from dataclasses import asdict, dataclass
from enum import StrEnum
import json

from intelligence.entity_conversation import Record
from tide.model import AuthorizationContext, Principal, SourceReference


class Kind(StrEnum):
    TEXT = "text"
    METADATA = "metadata"
    ENTITY = "entity"
    EDGE = "edge"
    TEMPORAL = "temporal"
    NUMBER = "number"
    CELL = "cell"
    REGION = "region"
    PRIMITIVE = "primitive"
    DERIVED = "derived"


class State(StrEnum):
    EXACT = "exact"
    ESTIMATE = "estimate"
    INTERPRETATION = "interpretation"
    UNKNOWN = "unknown"
    ABSENT = "absent"
    EMPTY = "verified_empty"
    INSUFFICIENT = "insufficient"
    CONFLICT = "conflict"


@dataclass(frozen=True)
class Item:
    source: SourceReference
    projection: str
    publication: str
    authority: AuthorizationContext
    generation: str
    locator: str
    resource_type: str
    provenance: str
    kind: Kind
    payload: str
    subject: str = ""
    predicate: str = ""
    unit: str = ""
    effective_time: str = ""
    observed: str = ""
    state: State = State.EXACT
    operator: str = "source"
    contributors: tuple[str, ...] = ()
    schema: int = 3

    def __post_init__(self):
        if (type(self.schema) is not int or self.schema != 3 or not isinstance(self.kind, Kind)
                or not isinstance(self.state, State) or not isinstance(self.source, SourceReference)
                or not isinstance(self.authority, AuthorizationContext)):
            raise ValueError("incompatible item")
        if not all(isinstance(s, str) and s.strip() for s in (
                self.projection, self.publication, self.generation, self.locator, self.resource_type,
                self.provenance, self.operator, self.payload, *self.contributors)):
            raise ValueError("incomplete provenance")
        if not isinstance(self.contributors, tuple) or not all(isinstance(s, str) for s in (
                self.subject, self.predicate, self.unit, self.effective_time, self.observed)):
            raise ValueError("invalid annotation")
        value = json.loads(self.payload)
        if canonical(value) != self.payload:
            raise ValueError("noncanonical payload")
        if self.kind == Kind.DERIVED and (not self.contributors or self.operator == "source"):
            raise ValueError("unsupported conclusion")
        if self.kind == Kind.NUMBER and (type(value) not in (int, float) or not self.unit.strip()):
            raise ValueError("invalid quantity")
        if self.state == State.EMPTY and not self.observed:
            raise ValueError("missing coverage reference")

    @classmethod
    def capture(cls, record, auth, publication, generation):
        return cls(SourceReference(record.source_instance, record.projection, record.resource),
                   record.projection, publication, auth, generation, record.document_id, record.kind,
                   record.repository, Kind.METADATA, canonical(asdict(record)), record.title)

    def restore(self):
        record = Record(**json.loads(self.payload))
        if self != Item.capture(record, self.authority, self.publication, self.generation):
            raise ValueError("inconsistent record")
        return record

    def serialize(self):
        return canonical(asdict(self))

    @classmethod
    def read(cls, data):
        raw = json.loads(data)
        if raw.get("schema") != 3 or not isinstance(raw.get("contributors"), list):
            raise ValueError("unknown version")
        context = raw["authority"]
        raw.update(source=SourceReference(**raw["source"]), kind=Kind(raw["kind"]),
                   state=State(raw["state"]), contributors=tuple(raw["contributors"]),
                   authority=AuthorizationContext(Principal(**context["principal"]), context["policy_epoch"]))
        item = cls(**raw)
        if item.serialize() != data:
            raise ValueError("noncanonical item")
        return item


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


@dataclass(frozen=True)
class Proof:
    operator: str
    alternatives: tuple[tuple[str, ...], ...]


class Dependencies:
    """OR of complete AND groups, topological input, one authenticated turn."""
    def __init__(self, auth, leaves, steps):
        if len(leaves) + len(steps) > 320:
            raise ValueError("proof budget")
        self.leaves = dict(leaves)
        self.steps = dict(steps)
        depths = {}
        for name, item in self.leaves.items():
            if item.authority != auth or name != item.locator or item.state != State.EXACT or item.kind == Kind.DERIVED:
                raise ValueError("invalid source")
            depths[name] = 0
        for name, proof in self.steps.items():
            if (not name or name in depths or not proof.operator or not 1 <= len(proof.alternatives) <= 8
                    or any(not 1 <= len(group) <= 16 for group in proof.alternatives)):
                raise ValueError("invalid derivation")
            inputs = {k for group in proof.alternatives for k in group}
            if not inputs <= depths.keys() or max(depths[k] for k in inputs) >= 8:
                raise ValueError("missing, cyclic or too deep")
            depths[name] = 1 + max(depths[k] for k in inputs)
        self.reverse = {key:set() for key in depths}
        for name, proof in self.steps.items():
            for group in proof.alternatives:
                for key in group:
                    self.reverse[key].add(name)

    def impacted(self, changes):
        """Reverse closure for changed sources or changed operator versions."""
        dirty = set(changes)
        if not dirty <= self.reverse.keys():
            raise ValueError("unknown dependency")
        pending = list(dirty)
        while pending:
            more = self.reverse[pending.pop()] - dirty
            pending.extend(more)
            dirty.update(more)
        return dirty

    def affected(self, current):
        dirty = {k for k, item in self.leaves.items() if current.get(k) != item}
        return self.impacted(dirty)

    def witnesses(self, current, eligible, verify):
        # Revalidate every surviving alternative independently before selection.
        live = {k: (k,) for k, v in self.leaves.items() if current.get(k) == v and eligible(v) is True}
        for name, proof in self.steps.items():
            for group in proof.alternatives:
                if all(k in live for k in group):
                    keys = tuple(dict.fromkeys(x for k in group for x in live[k]))
                    if verify(name, proof.operator, tuple(current[k] for k in keys)) is True:
                        live[name] = keys
                        break
        return live
