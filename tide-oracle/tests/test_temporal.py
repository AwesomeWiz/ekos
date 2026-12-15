from datetime import datetime, timedelta, timezone

import pytest

from tide_oracle.errors import OracleInputError
from tide_oracle.temporal import Point, TxInterval, ValidInterval, format_instant, parse_instant, require_epoch

T0 = datetime(2026, 1, 1, tzinfo=timezone.utc)


def test_equivalent_offsets_denote_the_same_instant():
    z = parse_instant("2026-01-10T00:00:00Z", "t")
    plus = parse_instant("2026-01-10T00:00:00+00:00", "t")
    india = parse_instant("2026-01-10T05:30:00+05:30", "t")
    assert z == plus == india and z.utcoffset() == timedelta(0)


@pytest.mark.parametrize("value", ["2026-01-10T00:00:00", "2026-01-10", "yesterday", "", 5, None])
def test_instants_require_an_explicit_offset(value):
    with pytest.raises(OracleInputError):
        parse_instant(value, "t")


def test_canonical_instant_text_is_utc_isoformat():
    assert format_instant(parse_instant("2026-01-10T05:30:00+05:30", "t")) == "2026-01-10T00:00:00+00:00"
    assert format_instant(parse_instant("2026-01-10T00:00:00.250Z", "t")) == "2026-01-10T00:00:00.250000+00:00"


def test_valid_interval_is_half_open():
    interval = ValidInterval(T0, T0 + timedelta(days=9))
    assert interval.contains(T0)
    assert interval.contains(T0 + timedelta(days=9) - timedelta(microseconds=1))
    assert not interval.contains(T0 + timedelta(days=9))
    assert not interval.contains(T0 - timedelta(microseconds=1))


def test_open_ended_valid_interval():
    interval = ValidInterval(T0, None)
    assert interval.contains(T0 + timedelta(days=36500)) and not interval.contains(T0 - timedelta(seconds=1))


def test_transaction_interval_is_half_open():
    interval = TxInterval(2, 5)
    assert [epoch for epoch in range(8) if interval.contains(epoch)] == [2, 3, 4]
    assert [epoch for epoch in range(8) if TxInterval(4, None).contains(epoch)] == [4, 5, 6, 7]


@pytest.mark.parametrize("start,end,head,expected", [
    (2, 5, 6, False), (2, 6, 6, False), (2, None, 6, False),
    (7, None, 6, True), (2, 7, 6, True), (6, None, 6, False),
])
def test_uncommitted_boundaries_relative_to_the_head(start, end, head, expected):
    assert TxInterval(start, end).references_uncommitted(head) is expected


def test_zero_or_negative_width_intervals_are_rejected():
    with pytest.raises(OracleInputError, match="positive width"):
        TxInterval.parse(3, 3, "f")
    with pytest.raises(OracleInputError, match="positive width"):
        ValidInterval.parse("2026-01-02T00:00:00Z", "2026-01-01T00:00:00Z", "f")


@pytest.mark.parametrize("value", [-1, True, 1.5, "3", None])
def test_epochs_reject_non_integers(value):
    with pytest.raises(OracleInputError):
        require_epoch(value, "e")


def test_read_point_must_not_be_after_the_head():
    assert Point(T0, 6).within_head(6) and Point(T0, 5).within_head(6)
    assert not Point(T0, 7).within_head(6)
