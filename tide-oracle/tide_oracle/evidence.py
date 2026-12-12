"""Evidence bundle models (oracle reference for A1; TIDE §6.3, §11; proposed C-10, C-13, C-14).

Everything here is an **oracle-internal, provisional** representation. The shared
evidence types are owned by Abhishikth (TIDE-ADR-03) and are not published yet.
Field names follow the proposed contracts where they exist. Fields the contracts
leave open are listed as provisional decisions E-1..E-9 in the README.

Model:

* ``WitnessAtom``: one fact version used by a witness, with its immutable
  primary and additional source versions and the resources that authorized it.
* ``Witness``: one complete derivation, a conjunction of atoms in template join
  order (one atom for ownership and membership; Issue, Resolves,
  CommitWithAuthor, Author for resolvers).
* ``RowEvidence``: an output row and the disjunction of all its authorized
  complete witnesses. A row is supported while at least one witness remains.
* ``EvidenceBundleDraft``: the exact payload, every row's witnesses, the read and
  snapshot context, separate epochs, coverage, expiry, record and source
  dependencies, and guards. A draft carries no storage state: ``READY`` / ``DIRTY``
  belong to the store (O-8).
* ``CompiledEvidence``: result *status* and evidence *completeness* side by
  side. They differ: an exact result whose evidence cannot be kept complete
  (for example over a caller's budget) is still exact, but its evidence is
  ``incomplete`` and no draft is offered for installation.

The wire representation of a draft (``to_dict``) is deterministic canonical JSON
input. It contains authorization resource ids, so it is internal research data,
never an end-user response (I3; C-10 "dependency details remain private").
"""

from dataclasses import dataclass
from datetime import datetime
from enum import Enum

from .acl import required_resources
from .canonical import canonical_json
from .guards import LogicalGuard
from .judgment import Status
from .schema import FactRecord, SourceVersion
from .temporal import format_instant

EVIDENCE_SCHEMA_VERSION = "tide-oracle-evidence-v0"  # provisional; shared bundle schema pending (O-7, C-13)
KEY_SCHEMA_VERSION = "tide-oracle-key-v0"  # provisional; shared key codec pending (C-14)
ACCOUNTING_VERSION = "tide-oracle-accounting-v0"  # canonical JSON bytes of the draft only (E-8)

# wire field holding the row list, and the projected identity fields of a row
ROW_FIELDS = {
    "service_owners": ("owner_id",),
    "open_high_priority": ("issue_id",),
    "count_open_high_priority": ("issue_id",),
    "issue_resolvers": ("commit_id", "author_id"),
}
# join order of a witness
WITNESS_RELATIONS = {
    "service_owners": ("ownership",),
    "open_high_priority": ("issue",),
    "count_open_high_priority": ("issue",),
    "issue_resolvers": ("issue", "resolves", "commit_with_author", "author"),
}


class Completeness(str, Enum):
    COMPLETE = "complete"  # every authorized complete witness, dependency and guard is present
    INCOMPLETE = "incomplete"  # exact result, but complete evidence could not be kept; nothing to install
    NONE = "none"  # no exact result, so no evidence exists


@dataclass(frozen=True, slots=True, order=True)
class SourceRef:
    source_id: str
    version: str
    resource_id: str

    @classmethod
    def of(cls, source: SourceVersion) -> "SourceRef":
        return cls(source.source_id, source.version, source.resource_id)

    def to_dict(self) -> dict:
        return {"source_id": self.source_id, "version": self.version, "resource_id": self.resource_id}


@dataclass(frozen=True, slots=True, order=True)
class FactRef:
    """C-10 ``RecordDependency{tenant, fact_id, version}``."""

    tenant: str
    fact_id: str
    version: str

    def to_dict(self) -> dict:
        return {"tenant": self.tenant, "fact_id": self.fact_id, "version": self.version}


@dataclass(frozen=True, slots=True)
class WitnessAtom:
    fact: FactRef
    relation: str
    source: SourceRef
    additional_sources: tuple[SourceRef, ...]  # sorted, primary excluded (as in the packet record)
    resources: frozenset[str]  # every resource the atom needed to be readable (internal)

    @classmethod
    def of(cls, record: FactRecord) -> "WitnessAtom":
        return cls(FactRef(*record.version_key), record.relation, SourceRef.of(record.source),
                   tuple(SourceRef.of(source) for source in record.additional_sources),
                   required_resources(record))

    @property
    def sources(self) -> tuple[SourceRef, ...]:
        return (self.source, *self.additional_sources)

    def reference(self) -> list:
        """The AT01 witness reference (P-02), rebuilt from the atom alone."""
        reference: list = [self.fact.tenant, self.fact.fact_id, self.fact.version,
                           self.source.source_id, self.source.version]
        if self.additional_sources:
            reference.append([[source.source_id, source.version] for source in self.additional_sources])
        return reference

    def to_dict(self) -> dict:
        return {"fact": self.fact.to_dict(), "relation": self.relation, "source": self.source.to_dict(),
                "additional_sources": [source.to_dict() for source in self.additional_sources],
                "resources": sorted(self.resources)}


Witness = tuple[WitnessAtom, ...]


@dataclass(frozen=True, slots=True)
class RowEvidence:
    row: tuple[str, ...]
    witnesses: tuple[Witness, ...]

    def to_dict(self, fields: tuple[str, ...]) -> dict:
        return {**dict(zip(fields, self.row)),
                "witnesses": [[atom.to_dict() for atom in witness] for witness in self.witnesses]}


def render_payload(template: str, rows: tuple[RowEvidence, ...]) -> dict:
    """The exact wire payload that a set of row evidence supports (template result shape)."""
    fields = ROW_FIELDS[template]
    if template == "service_owners":
        wire_rows = [{"owner_id": row.row[0], "witnesses": [witness[0].reference() for witness in row.witnesses]}
                     for row in rows]
    else:
        wire_rows = [{**dict(zip(fields, row.row)),
                      "witnesses": [[atom.reference() for atom in witness] for witness in row.witnesses]}
                     for row in rows]
    if template == "count_open_high_priority":
        return {"visible_count": len(wire_rows), "evidence": wire_rows}
    return {"rows": wire_rows}


@dataclass(frozen=True, slots=True)
class CanonicalKey:
    """C-14 key fields. AT01 packets carry fixed points only, so both modes are ``fixed``."""

    tenant: str
    principal_id: str
    template_id: str
    template_version: int
    canonical_params: tuple[tuple[str, str], ...]
    valid_mode: str
    fixed_t: datetime | None
    tx_mode: str
    fixed_s: int | None
    semantic_mapping_ref: tuple[str, str] | None  # (revision, digest) for membership templates
    key_schema_version: str = KEY_SCHEMA_VERSION

    def to_dict(self) -> dict:
        return {"tenant": self.tenant, "principal_id": self.principal_id, "template_id": self.template_id,
                "template_version": self.template_version, "canonical_params": dict(self.canonical_params),
                "valid_mode": self.valid_mode,
                "fixed_t_or_null": None if self.fixed_t is None else format_instant(self.fixed_t),
                "tx_mode": self.tx_mode, "fixed_s_or_null": self.fixed_s,
                "semantic_mapping_ref": (None if self.semantic_mapping_ref is None else
                                         {"revision": self.semantic_mapping_ref[0],
                                          "digest": self.semantic_mapping_ref[1]}),
                "key_schema_version": self.key_schema_version}


@dataclass(frozen=True, slots=True)
class CoverageRef:
    """Shape of C-05 ``coverage_ref``. Packet v1 cannot express required partitions (E-5)."""

    tenant: str
    query_scope: str
    snapshot_id: str
    valid_at: datetime
    known_epoch: int
    completion: str  # "certified": the packet's complete flag was true

    def to_dict(self) -> dict:
        return {"tenant": self.tenant, "query_scope": self.query_scope, "required_partitions": None,
                "snapshot_id": self.snapshot_id,
                "point": {"valid_at": format_instant(self.valid_at), "known_epoch": self.known_epoch},
                "completion": self.completion}


@dataclass(frozen=True, slots=True)
class EvidenceBundleDraft:
    key: CanonicalKey
    payload: dict  # the exact wire payload (rows or count), excluding status
    rows: tuple[RowEvidence, ...]
    context: dict  # the exact result's read and snapshot context (provenance of the answer)
    committed_epoch: int  # head of the captured view
    compile_epoch: int  # E-3: equals committed_epoch for a fresh compile
    last_validated_epoch: int  # starts at compile_epoch; only explicit compatible validation advances it
    policy_epoch: int
    coverage: CoverageRef
    resolution_valid_at: datetime
    expires_at: datetime | None  # next possible relevant valid-time boundary; None means no bound needed
    record_dependencies: tuple[FactRef, ...]  # union over every atom of every alternative witness
    source_dependencies: tuple[SourceRef, ...]  # union of primary and additional source versions
    guards: tuple[LogicalGuard, ...]
    schema_version: str = EVIDENCE_SCHEMA_VERSION

    @property
    def tenant(self) -> str:
        return self.key.tenant

    @property
    def template(self) -> str:
        return self.key.template_id

    def atoms(self) -> tuple[WitnessAtom, ...]:
        return tuple(atom for row in self.rows for witness in row.witnesses for atom in witness)

    def witness_count(self) -> int:
        return sum(len(row.witnesses) for row in self.rows)

    def _content(self) -> dict:
        return {
            "schema_version": self.schema_version,
            "key": self.key.to_dict(),
            "status": Status.EXACT.value,
            "payload": self.payload,
            "rows": [row.to_dict(ROW_FIELDS[self.template]) for row in self.rows],
            "context": self.context,
            "epochs": {"committed": self.committed_epoch, "compile": self.compile_epoch,
                       "last_validated": self.last_validated_epoch, "policy": self.policy_epoch},
            "coverage_ref": self.coverage.to_dict(),
            "expiry": {"resolution_valid_at": format_instant(self.resolution_valid_at),
                       "expires_at": None if self.expires_at is None else format_instant(self.expires_at)},
            "dependencies": {"records": [ref.to_dict() for ref in self.record_dependencies],
                             "sources": [ref.to_dict() for ref in self.source_dependencies]},
            "guards": [guard.to_dict() for guard in self.guards],
        }

    @property
    def size(self) -> dict:
        """Measured footprint of the draft itself (index and storage overhead excluded, E-8)."""
        return {"accounting_version": ACCOUNTING_VERSION,
                "encoded_bytes": len(canonical_json(self._content()).encode("utf-8")),
                "rows": len(self.rows), "witnesses": self.witness_count(), "atoms": len(self.atoms())}

    def to_dict(self) -> dict:
        return {**self._content(), "size": self.size}


@dataclass(frozen=True, slots=True)
class CompiledEvidence:
    checkpoint_id: str
    status: Status
    completeness: Completeness
    reason: str | None  # internal reason for INCOMPLETE / NONE
    bundle: EvidenceBundleDraft | None

    def __post_init__(self) -> None:
        if (self.bundle is not None) != (self.completeness is Completeness.COMPLETE):
            raise ValueError("only complete evidence carries a draft bundle")
        if (self.status is Status.EXACT) == (self.completeness is Completeness.NONE):
            raise ValueError("exact results have evidence (complete or incomplete); abstentions have none")

    def to_dict(self) -> dict:
        return {"status": self.status.value, "evidence_completeness": self.completeness.value,
                "reason": self.reason, "bundle": None if self.bundle is None else self.bundle.to_dict()}
