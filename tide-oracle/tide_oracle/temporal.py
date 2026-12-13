"""Bitemporal primitives: UTC valid time and integer transaction epochs.

Both axes use half-open intervals ``[start, end)``; an open end (``None``) means
unbounded. These rules come from the TIDE specification's bitemporal model
(valid time in UTC, transaction time as committed integer epochs) and are
implemented here without reference to any production helper.
"""

from dataclasses import dataclass
from datetime import datetime, timezone

from .errors import OracleInputError

UTC = timezone.utc


def parse_instant(value: object, path: str) -> datetime:
    """Parse an ISO-8601 instant that carries an explicit UTC offset; return it in UTC."""
    if type(value) is not str or not value:
        raise OracleInputError(path, "expected an ISO-8601 timestamp string")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        raise OracleInputError(path, "not an ISO-8601 timestamp") from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise OracleInputError(path, "timestamp must carry an explicit UTC offset")
    return parsed.astimezone(UTC)


def format_instant(instant: datetime) -> str:
    """Canonical text for an instant: UTC ``isoformat`` (``+00:00``, not ``Z``).

    Provisional decision P-04: this matches the AT01 comparator's context field.
    """
    if instant.tzinfo is None:
        raise ValueError("format_instant requires an aware datetime")
    return instant.astimezone(UTC).isoformat()


def require_epoch(value: object, path: str) -> int:
    """A transaction epoch or policy epoch: a non-negative integer (booleans rejected)."""
    if type(value) is not int or value < 0:
        raise OracleInputError(path, "expected a non-negative integer epoch")
    return value


@dataclass(frozen=True, slots=True)
class ValidInterval:
    start: datetime
    end: datetime | None

    @classmethod
    def parse(cls, start: object, end: object, path: str) -> "ValidInterval":
        begin = parse_instant(start, f"{path}.valid_from")
        finish = None if end is None else parse_instant(end, f"{path}.valid_to")
        if finish is not None and finish <= begin:
            raise OracleInputError(f"{path}.valid_to", "valid-time interval must have positive width")
        return cls(begin, finish)

    def contains(self, instant: datetime) -> bool:
        return self.start <= instant and (self.end is None or instant < self.end)


@dataclass(frozen=True, slots=True)
class TxInterval:
    start: int
    end: int | None

    @classmethod
    def parse(cls, start: object, end: object, path: str) -> "TxInterval":
        begin = require_epoch(start, f"{path}.tx_from")
        finish = None if end is None else require_epoch(end, f"{path}.tx_to")
        if finish is not None and finish <= begin:
            raise OracleInputError(f"{path}.tx_to", "transaction interval must have positive width")
        return cls(begin, finish)

    def contains(self, epoch: int) -> bool:
        return self.start <= epoch and (self.end is None or epoch < self.end)

    def references_uncommitted(self, committed_head: int) -> bool:
        """True if either boundary names an epoch after the committed head.

        A version that starts, or is closed, by a transaction the snapshot has not
        committed cannot support an exact answer at that snapshot.
        """
        return self.start > committed_head or (self.end is not None and self.end > committed_head)


@dataclass(frozen=True, slots=True)
class Point:
    """The resolved bitemporal read point: valid instant ``t`` and known epoch ``k``."""

    valid_at: datetime
    known_epoch: int

    def within_head(self, committed_head: int) -> bool:
        """A read point is supportable only at or before the committed head."""
        return self.known_epoch <= committed_head
