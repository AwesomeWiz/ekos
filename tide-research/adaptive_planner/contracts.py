"""Typed inputs, strategy ports and outcomes for the offline experiment."""

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from tide.evaluator import ExactResult
from tide.issue_evaluator import IssueCountResult, IssueListResult, IssueResolverResult
from tide.issue_model import EntityId
from tide.issue_snapshot import MappingIdentity
from tide.model import AuthorizationContext, FactReference, SnapshotPoint, SourceReference, validate_identifier
from tide.templates import BoundQuery

ExactAnswer = ExactResult | IssueListResult | IssueCountResult | IssueResolverResult


class Route(StrEnum):
    FRESH = "fresh_exact"
    REUSE = "validated_tide_reuse"
    TEMPORAL = "temporal_graph"
    VECTOR = "vector"
    LEXICAL = "bm25"
    VISUAL = "visual"
    GRAPH = "multi_hop_graph"
    DATABASE = "structured_database"
    GRAPHRAG = "graphrag"


class Intent(StrEnum):
    LOOKUP = "lookup"
    LEXICAL = "lexical"
    SEMANTIC = "semantic"
    HISTORICAL = "historical"
    DEPENDENCY = "dependency"
    VISUAL = "visual"
    TABLE = "table"
    CROSS_DOCUMENT = "cross_document"


class AnswerKind(StrEnum):
    EVIDENCE = "ranked_evidence"
    ROWS = "exact_rows"
    COUNT = "exact_count"


class Modality(StrEnum):
    TEXT = "text"
    GRAPH = "graph"
    IMAGE = "image"
    TABLE = "table"


class Reasoning(StrEnum):
    LOOKUP = "lookup"
    MULTI_HOP = "multi_hop"
    CROSS_DOCUMENT = "cross_document"


class Status(StrEnum):
    EXACT = "exact"
    SUFFICIENT = "heuristically_sufficient"
    PARTIAL = "partial"
    MISSING = "missing_evidence"
    CONFLICT = "conflicting_evidence"
    UNSUPPORTED = "unsupported"
    UNAVAILABLE = "unavailable"
    FAILED = "retrieval_failed"
    DENIED = "authorization_denied"
    AUTH_UNAVAILABLE = "authorization_unavailable"
    BUDGET = "budget_exhausted"
    CANCELLED = "cancelled"


@dataclass(frozen=True, slots=True)
class Cost:
    cpu_ms: int = 0
    elapsed_ms: int = 0
    tokens: int = 0
    inferences: int = 0

    def __post_init__(self) -> None:
        if any(type(value) is not int or value < 0 for value in self.units):
            raise ValueError("Costs must be non-negative integers.")

    @property
    def units(self) -> tuple[int, int, int, int]:
        return self.cpu_ms, self.elapsed_ms, self.tokens, self.inferences

    def __add__(self, other: "Cost") -> "Cost":
        return Cost(*(a + b for a, b in zip(self.units, other.units)))

    def fits(self, limit: "Cost") -> bool:
        return all(a <= b for a, b in zip(self.units, limit.units))


@dataclass(frozen=True, slots=True)
class Budget:
    limit: Cost
    max_steps: int
    max_invocations: int

    def __post_init__(self) -> None:
        for value in (self.max_steps, self.max_invocations):
            if type(value) is not int or value < 0:
                raise ValueError("Step and invocation limits must be non-negative integers.")


@dataclass(frozen=True, slots=True)
class Need:
    name: str
    modality: Modality

    def __post_init__(self) -> None:
        validate_identifier(self.name)
        if not isinstance(self.modality, Modality):
            raise ValueError("Evidence needs require a declared modality.")


@dataclass(frozen=True, slots=True)
class ExactBinding:
    query: BoundQuery
    snapshot_id: str
    mapping: MappingIdentity | None = None


@dataclass(frozen=True, slots=True)
class Query:
    query_id: str
    question: str
    intent: Intent
    answer: AnswerKind
    authorization: AuthorizationContext
    scope: frozenset[str]
    capabilities: frozenset[Route]
    budget: Budget
    entities: tuple[EntityId, ...] = ()
    point: SnapshotPoint | None = None
    reasoning: Reasoning = Reasoning.LOOKUP
    needs: frozenset[Need] = frozenset()
    exact: ExactBinding | None = None

    @property
    def requires_exact(self) -> bool:
        return self.answer is not AnswerKind.EVIDENCE


@dataclass(frozen=True, slots=True)
class Evidence:
    evidence_id: str
    need: Need
    value: str
    source: SourceReference
    locator: str
    strategy_id: str
    authorization: AuthorizationContext
    point: SnapshotPoint | None = None
    dependencies: frozenset[FactReference] = frozenset()
    relevance: float | None = None  # Provider-local rank signal, never a probability.


@dataclass(frozen=True, slots=True)
class Capability:
    strategy_id: str
    route: Route
    intents: frozenset[Intent]
    modalities: frozenset[Modality] = frozenset()
    reasoning: frozenset[Reasoning] = frozenset({Reasoning.LOOKUP})
    historical: bool = False


@dataclass(frozen=True, slots=True)
class Estimate:
    allocation: Cost
    utility: int  # Labeled heuristic points on a common 0–1000 scale.

    def __post_init__(self) -> None:
        if type(self.utility) is not int or not 0 <= self.utility <= 1000:
            raise ValueError("Utility must be an integer between 0 and 1000.")


@dataclass(frozen=True, slots=True)
class Attempt:
    allocation: Cost
    deadline: float
    max_evidence: int
    checkpoint: Callable[[], None]
    can_read: Callable[[str], bool]


@dataclass(frozen=True, slots=True)
class Batch:
    evidence: tuple[Evidence, ...] = ()
    exact: ExactAnswer | None = None
    failure: Status | None = None
    # A cooperative provider may report its used units for overrun detection.
    used: Cost | None = None


class Strategy(Protocol):
    @property
    def capability(self) -> Capability: ...

    def estimate(self, query: Query) -> Estimate: ...

    def execute(self, query: Query, targets: frozenset[Need], attempt: Attempt) -> Batch: ...


class Policy(Protocol):
    def __call__(
        self, context: AuthorizationContext, resources: frozenset[str], facts: frozenset[FactReference],
    ) -> bool: ...


@dataclass(frozen=True, slots=True)
class Decision:
    strategy_id: str
    route: Route
    reason: str
    score: int | None = None


@dataclass(frozen=True, slots=True)
class Step:
    strategy_id: str
    route: Route
    targets: frozenset[Need]
    allocation: Cost
    after: str | None  # Previous step must finish or be skipped.
    fallback_to: str | None  # Next step on missing evidence, safe failure or budget skip.


@dataclass(frozen=True, slots=True)
class Plan:
    steps: tuple[Step, ...]
    decisions: tuple[Decision, ...]
    terminal: Status | None = None
    truncated: bool = False


@dataclass(frozen=True, slots=True)
class Event:
    strategy_id: str
    status: Status


@dataclass(frozen=True, slots=True)
class Outcome:
    status: Status
    plan: Plan
    events: tuple[Event, ...] = ()
    reserved: Cost = Cost()
    evidence: tuple[Evidence, ...] = ()
    exact: ExactAnswer | None = None
