"""Keep canonical R2 and TIDE identities while adding representation-specific data."""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Protocol

from adaptive_planner.contracts import Cost, Evidence, ExactAnswer, Modality, Need, Query
from model_runtime.contracts import Budget, Control, ImageInput
from tide.issue_model import EntityId
from tide.model import AuthorizationContext, SnapshotPoint, SourceReference, TimeBasis, validate_identifier


class Kind(StrEnum):
    TEXT = "text"
    IMAGE = "image"
    TABLE = "table"
    CHART = "chart"
    DIAGRAM = "diagram"
    AUDIO_TRANSCRIPT = "audio_transcript"
    VIDEO_TRANSCRIPT = "video_transcript"
    KEYFRAME = "keyframe"


MODALITY = {
    Kind.TEXT: Modality.TEXT, Kind.IMAGE: Modality.IMAGE, Kind.TABLE: Modality.TABLE, Kind.CHART: Modality.TABLE,
    Kind.DIAGRAM: Modality.GRAPH, Kind.AUDIO_TRANSCRIPT: Modality.TEXT, Kind.VIDEO_TRANSCRIPT: Modality.TEXT,
    Kind.KEYFRAME: Modality.IMAGE,
}


class Trust(StrEnum):
    NATIVE = "native"
    REVIEWED = "reviewed"
    PROVISIONAL = "provisional"


@dataclass(frozen=True, order=True, slots=True)
class Page:
    number: int
    span: tuple[int, int] | None = None
    box: tuple[Decimal, Decimal, Decimal, Decimal] | None = None  # normalized left/top/right/bottom


@dataclass(frozen=True, order=True, slots=True)
class Cells:
    sheet: str
    row: int | None = None
    column: str | None = None


@dataclass(frozen=True, order=True, slots=True)
class ChartLocation:
    page: int
    element: str
    series: str | None = None


@dataclass(frozen=True, order=True, slots=True)
class DiagramLocation:
    page: int
    element: str


@dataclass(frozen=True, order=True, slots=True)
class Media:
    start_ms: int
    end_ms: int
    keyframe_ms: int | None = None
    region: Page | None = None


Locator = Page | Cells | ChartLocation | DiagramLocation | Media


@dataclass(frozen=True, slots=True)
class Quantity:
    value: Decimal
    unit: str

    def __post_init__(self):
        if not isinstance(self.value, Decimal) or not self.value.is_finite() or (
            len(self.value.as_tuple().digits) > 30 or abs(self.value.adjusted()) > 100
        ):
            raise ValueError("A finite bounded decimal quantity is required.")
        validate_identifier(self.unit)


Scalar = str | bool | int | date | Decimal | Quantity


@dataclass(frozen=True, slots=True)
class Field:
    subject: EntityId | str  # Opaque source-local binding when no canonical entity exists.
    predicate: str

    def __post_init__(self):
        validate_identifier(self.predicate)
        if isinstance(self.subject, str):
            validate_identifier(self.subject)
        elif not isinstance(self.subject, EntityId):
            raise ValueError("Expected a canonical entity or an opaque binding.")


@dataclass(frozen=True, slots=True)
class Observation:
    field: Field
    value: Scalar


class ColumnKind(StrEnum):
    TEXT = "text"
    NUMBER = "number"
    BOOLEAN = "boolean"
    DATE = "date"


@dataclass(frozen=True, slots=True)
class Column:
    name: str
    kind: ColumnKind
    unit: str | None = None


@dataclass(frozen=True, slots=True)
class Row:
    row_id: str
    source_row: int
    values: tuple[Scalar | None, ...] = field(repr=False)


@dataclass(frozen=True, slots=True)
class Table:
    sheet: str
    columns: tuple[Column, ...]
    rows: tuple[Row, ...] = field(repr=False)
    complete: bool = False  # Complete only for this declared sheet slice.


@dataclass(frozen=True, slots=True)
class Edge:
    start: EntityId
    end: EntityId
    relation: str
    locator: DiagramLocation
    explicit: bool = True


@dataclass(frozen=True, slots=True)
class Diagram:
    nodes: tuple[tuple[EntityId, DiagramLocation], ...]
    edges: tuple[Edge, ...]


@dataclass(frozen=True, slots=True)
class Artifact:
    base: Evidence = field(repr=False)
    kind: Kind
    locator: Locator = field(repr=False)
    payload: str | Table | Diagram | ImageInput = field(repr=False)
    source_instance: str = "fixture"
    trust: Trust = Trust.PROVISIONAL
    extraction_method: str = "unspecified"
    extraction_confidence: Decimal | None = None  # Producer-local metadata.
    derivative: SourceReference | None = field(default=None, repr=False)
    roots: tuple[SourceReference, ...] = field(default=(), repr=False)
    observations: tuple[Observation, ...] = field(default=(), repr=False)
    time_basis: TimeBasis = TimeBasis.OBSERVED
    estimate: Cost = Cost()
    version: str = "r5-evidence-v1"

    @property
    def key(self) -> tuple:
        base = self.base
        derivative = self.derivative
        source = base.source
        return (self.source_instance, source.source_id, source.version, source.resource_id, base.evidence_id,
                derivative.source_id if derivative else "", derivative.version if derivative else "",
                derivative.resource_id if derivative else "")

    @property
    def lineage(self) -> tuple[SourceReference, ...]:
        return self.roots or (() if self.derivative else (self.base.source,))

    @property
    def sources(self) -> frozenset[SourceReference]:
        return frozenset((self.base.source, *self.roots, *((self.derivative,) if self.derivative else ())))


@dataclass(frozen=True, slots=True)
class Requirement:
    need: Need
    kinds: frozenset[Kind]
    required: bool = True
    point: SnapshotPoint | None = None
    interval: Media | None = None


class TableOp(StrEnum):
    LOOKUP = "lookup"
    FILTER = "filter"
    SORT = "sort"
    COUNT = "count"
    SUM = "sum"
    AVERAGE = "average"
    MIN = "min"
    MAX = "max"
    COMPARE = "compare"
    PERCENT = "percent"


class CompareOp(StrEnum):
    EQ = "eq"
    LT = "lt"
    LE = "le"
    GT = "gt"
    GE = "ge"


@dataclass(frozen=True, slots=True)
class Filter:
    column: str
    comparison: CompareOp
    value: Scalar


@dataclass(frozen=True, slots=True)
class Calculate:
    operation: TableOp
    column: str
    filters: tuple[Filter, ...] = ()
    denominator_column: str | None = None
    descending: bool = False


@dataclass(frozen=True, slots=True)
class Path:
    start: EntityId
    end: EntityId | None = None  # Omit end to check component identity.
    relation: str = "depends_on"
    max_depth: int = 3


@dataclass(frozen=True, slots=True)
class Compare:
    field: Field
    left: Need
    right: Need


@dataclass(frozen=True, slots=True)
class Claim:
    claim_id: str
    needs: frozenset[Need]
    proposition: Field | Calculate | Path | Compare
    value: Scalar | None = field(default=None, repr=False)  # None requests a bound value.
    min_independent: int = 1


@dataclass(frozen=True, slots=True)
class Request:
    query: Query = field(repr=False)
    requirements: tuple[Requirement, ...]
    claims: tuple[Claim, ...]
    partial_allowed: bool = False
    max_context_bytes: int = 16_384
    max_items: int = 16
    inference: Budget = Budget(max_calls=0)


class ClaimState(StrEnum):
    DIRECT = "direct"
    DERIVED = "derived"
    PARTIAL = "partial"
    UNSUPPORTED = "unsupported"
    CONTRADICTED = "contradicted"
    UNVERIFIABLE = "unverifiable"


class Status(StrEnum):
    EXACT = "exact"
    SUPPORTED = "supported"
    PARTIAL = "partial"
    INSUFFICIENT = "insufficient_evidence"
    CONFLICT = "conflict"
    UNAVAILABLE = "unavailable"
    DENIED = "authorization_denied"
    AUTH_UNAVAILABLE = "authorization_unavailable"
    BUDGET = "budget_exhausted"
    UNSUPPORTED = "unsupported"


class Relation(StrEnum):
    SUPPORTS = "supports"
    CONTRADICTS = "contradicts"
    DERIVED_FROM = "derived_from"
    COMPLEMENTS = "complements"
    DUPLICATES = "duplicates"


@dataclass(frozen=True, slots=True)
class Link:
    relation: Relation
    left: tuple
    right: tuple


@dataclass(frozen=True, slots=True)
class Citation:
    evidence_key: tuple = field(repr=False)
    source: SourceReference = field(repr=False)
    locator: Locator = field(repr=False)
    point: SnapshotPoint | None = None


@dataclass(frozen=True, slots=True)
class Finding:
    claim_id: str
    state: ClaimState
    method: str
    value: object = field(default=None, repr=False)
    support: tuple[Citation, ...] = field(default=(), repr=False)
    contradictions: tuple[Citation, ...] = field(default=(), repr=False)
    limitations: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Response:
    status: Status
    authorization: AuthorizationContext | None
    point: SnapshotPoint | None
    findings: tuple[Finding, ...] = field(default=(), repr=False)
    unanswered: tuple[str, ...] = ()
    exact: ExactAnswer | None = field(default=None, repr=False)
    graph: tuple[Link, ...] = field(default=(), repr=False)
    decisions: tuple[tuple[tuple, str], ...] = field(default=(), repr=False)
    evidence_count: int = 0
    duplicates: int = 0
    inference_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    answer: str | None = field(default=None, repr=False)


class Stance(StrEnum):
    SUPPORTS = "supports"
    CONTRADICTS = "contradicts"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class Judgment:
    evidence_key: tuple
    stance: Stance
    value: Scalar | None = field(default=None, repr=False)
    input_tokens: int = 0
    output_tokens: int = 0


class Assessor(Protocol):
    fixture: bool

    def assess(self, query: Query, claim: Claim, evidence: Artifact, control: Control) -> Judgment: ...
