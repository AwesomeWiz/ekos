"""Oracle judgments: exact answers (possibly empty) versus explicit abstention.

An exact result with zero rows is an *answer*: the certified scope contains no
qualifying visible data. ``insufficient_data`` means the oracle cannot decide the
answer from the authorized, certified input. ``unavailable`` means the read itself
cannot support exactness (policy view missing, uncommitted or inconsistent data).
The three are distinct types and can never be confused in the wire output.

Each judgment also carries an internal trace (reason codes, hidden-fact reasons,
counterevidence). The trace is never written to the AT01 stdout channel.
"""

from dataclasses import dataclass, field
from enum import Enum


class Status(str, Enum):
    EXACT = "exact"
    INSUFFICIENT_DATA = "insufficient_data"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True, slots=True)
class Exact:
    """`payload` holds the template-specific wire fields, excluding ``status``."""

    payload: dict

    status = Status.EXACT

    @property
    def is_empty(self) -> bool:
        rows = self.payload.get("rows", self.payload.get("evidence"))
        return rows is not None and len(rows) == 0


@dataclass(frozen=True, slots=True)
class Abstain:
    status: Status
    reason: str  # internal reason code, never serialized to stdout

    def __post_init__(self) -> None:
        if self.status is Status.EXACT:
            raise ValueError("an abstention cannot have status exact")


def insufficient(reason: str) -> Abstain:
    return Abstain(Status.INSUFFICIENT_DATA, reason)


def unavailable(reason: str) -> Abstain:
    return Abstain(Status.UNAVAILABLE, reason)


Outcome = Exact | Abstain


@dataclass(frozen=True, slots=True)
class Judgment:
    checkpoint_id: str
    outcome: Outcome
    context: dict | None = None
    trace: tuple = field(default=(), compare=False)

    def __post_init__(self) -> None:
        if isinstance(self.outcome, Exact) and self.context is None:
            raise ValueError("an exact judgment requires its read context")
        if isinstance(self.outcome, Abstain) and self.context is not None:
            raise ValueError("an abstention carries no context")

    def wire(self) -> dict:
        """The AT01 comparator representation: ``{"result": ..., "context": ...}``."""
        if isinstance(self.outcome, Exact):
            result = {"status": Status.EXACT.value, **self.outcome.payload}
        else:
            result = {"status": self.outcome.status.value}
        return {"result": result, "context": self.context}
