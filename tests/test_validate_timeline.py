'''validate_timeline: the three specified scenarios plus boundary cases.'''

from __future__ import annotations

import pytest

from app.models import IpSegment
from app.services import MAX_ADJACENT_OVERLAP_MS, validate_timeline, validate_timeline_or_raise
from app.services.timeline import TimelineValidationError


def row(seq: int, start_ms: int, end_ms: int) -> dict[str, int]:
    return {'seq': seq, 'start_ms': start_ms, 'end_ms': end_ms}


def test_normal_timeline_passes() -> None:
    report = validate_timeline([row(1, 0, 2000), row(2, 2100, 4000), row(3, 3950, 6000)])

    assert report.ok is True
    assert report.issues == ()
    assert report.segment_count == 3
    assert report.max_overlap_ms == 50


def test_overlap_over_limit_is_reported() -> None:
    report = validate_timeline([row(1, 0, 2000), row(2, 1750, 3500)])

    assert report.ok is False
    assert report.codes == ('overlap_exceeds_limit',)
    assert report.issues[0].seq == 2
    assert report.max_overlap_ms == 250
    assert 'limit 200 ms' in report.issues[0].detail


def test_time_reversal_is_reported() -> None:
    report = validate_timeline([row(1, 5000, 7000), row(2, 3000, 4800)])

    assert report.ok is False
    assert report.codes == ('time_reversed',)
    assert report.issues[0].seq == 2
    assert 'before seq 1' in report.issues[0].detail


def test_overlap_of_exactly_the_limit_is_allowed() -> None:
    report = validate_timeline([row(1, 0, 2000), row(2, 2000 - MAX_ADJACENT_OVERLAP_MS, 3800)])

    assert report.ok is True
    assert report.max_overlap_ms == MAX_ADJACENT_OVERLAP_MS


def test_one_millisecond_over_the_limit_fails() -> None:
    report = validate_timeline([row(1, 0, 2000), row(2, 2000 - MAX_ADJACENT_OVERLAP_MS - 1, 3800)])

    assert report.ok is False
    assert report.codes == ('overlap_exceeds_limit',)
    assert report.max_overlap_ms == MAX_ADJACENT_OVERLAP_MS + 1


def test_gaps_are_not_overlaps() -> None:
    report = validate_timeline([row(1, 0, 1000), row(2, 3000, 4000)])

    assert report.ok is True
    assert report.max_overlap_ms == 0


def test_rows_are_sorted_by_seq_before_checking() -> None:
    report = validate_timeline([row(3, 4000, 6000), row(1, 0, 2000), row(2, 2100, 3900)])

    assert report.ok is True
    assert report.segment_count == 3


def test_duplicate_seq_is_reported() -> None:
    report = validate_timeline([row(1, 0, 1000), row(1, 1000, 2000)])

    assert report.ok is False
    assert 'duplicate_seq' in report.codes
    assert report.issues[0].seq == 1


def test_start_not_before_end_is_reported() -> None:
    report = validate_timeline([row(1, 1000, 1000)])

    assert report.ok is False
    assert report.codes == ('start_not_before_end',)
    assert 'start_ms=1000' in report.issues[0].detail


def test_seq_below_one_is_reported() -> None:
    report = validate_timeline([row(0, 0, 100)])

    assert report.ok is False
    assert 'seq_not_positive' in report.codes


def test_negative_start_is_reported() -> None:
    report = validate_timeline([row(1, -10, 100)])

    assert report.ok is False
    assert 'start_negative' in report.codes


def test_empty_timeline_is_valid() -> None:
    report = validate_timeline([])

    assert report.ok is True
    assert report.segment_count == 0
    assert report.max_overlap_ms == 0


def test_orm_objects_are_accepted() -> None:
    segments = [
        IpSegment(seq=1, start_ms=0, end_ms=1000),
        IpSegment(seq=2, start_ms=1100, end_ms=2200),
    ]
    report = validate_timeline(segments)

    assert report.ok is True
    assert report.segment_count == 2


def test_missing_field_raises_value_error() -> None:
    with pytest.raises(ValueError, match='missing required field: end_ms'):
        validate_timeline([{'seq': 1, 'start_ms': 0}])


def test_or_raise_returns_report_when_valid() -> None:
    report = validate_timeline_or_raise([row(1, 0, 1000)])
    assert report.ok is True


def test_or_raise_raises_with_the_report_when_invalid() -> None:
    with pytest.raises(TimelineValidationError) as excinfo:
        validate_timeline_or_raise([row(1, 0, 2000), row(2, 1500, 3000)])
    assert excinfo.value.report.codes == ('overlap_exceeds_limit',)


def test_report_serialises_for_api_responses() -> None:
    payload = validate_timeline([row(1, 0, 2000), row(2, 1500, 3000)]).as_dict()

    assert payload['ok'] is False
    assert payload['segment_count'] == 2
    assert payload['max_overlap_ms'] == 500
    assert payload['issues'][0]['code'] == 'overlap_exceeds_limit'
