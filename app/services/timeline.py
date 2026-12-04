'''Application-level timeline validation for transcript segments.

The database enforces the single-row rule (a segment ends after it starts).
Cross-segment ordering is a business rule and lives here, because it depends on
the whole sequence: after sorting by seq the timeline must never go backwards,
and two adjacent segments may overlap by at most 200 ms (engine word timestamps
routinely overlap by a few tens of milliseconds).
'''

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

MAX_ADJACENT_OVERLAP_MS = 200


@dataclass(frozen=True)
class TimelineIssue:
    '''One failed rule for one segment (referenced by its seq).'''

    code: str
    seq: int
    detail: str

    def as_dict(self) -> dict[str, Any]:
        return {'code': self.code, 'seq': self.seq, 'detail': self.detail}


@dataclass(frozen=True)
class TimelineReport:
    '''Outcome of validate_timeline: a verdict plus every issue found.'''

    ok: bool
    segment_count: int
    max_overlap_ms: int
    issues: tuple[TimelineIssue, ...]

    @property
    def codes(self) -> tuple[str, ...]:
        return tuple(issue.code for issue in self.issues)

    def as_dict(self) -> dict[str, Any]:
        return {
            'ok': self.ok,
            'segment_count': self.segment_count,
            'max_overlap_ms': self.max_overlap_ms,
            'issues': [issue.as_dict() for issue in self.issues],
        }


def _field(segment: Any, name: str) -> int:
    '''Read seq/start_ms/end_ms from a mapping or from an ORM object.'''

    try:
        raw = segment[name] if isinstance(segment, Mapping) else getattr(segment, name)
    except (KeyError, AttributeError) as exc:
        raise ValueError(f'segment is missing required field: {name}') from exc
    try:
        return int(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(f'segment field {name} must be an integer, got {raw!r}') from exc


def validate_timeline(segments: Iterable[Any]) -> TimelineReport:
    '''Validate the timeline of a transcript.

    The input may be ORM objects, dataclasses or mappings exposing seq, start_ms
    and end_ms. Rows are sorted by seq before checking, so callers do not have to
    pre-sort. Checks, in order:

    * seq >= 1 and unique within the transcript;
    * 0 <= start_ms < end_ms;
    * time never goes backwards: start_ms is non-decreasing over seq;
    * adjacent overlap (previous end_ms - current start_ms) <= 200 ms.

    Returns a TimelineReport; ok is True only when no issue was found.
    '''

    rows: list[tuple[int, int, int]] = []
    for segment in segments:
        rows.append((
            _field(segment, 'seq'),
            _field(segment, 'start_ms'),
            _field(segment, 'end_ms'),
        ))
    rows.sort(key=lambda row: row[0])

    issues: list[TimelineIssue] = []
    max_overlap_ms = 0
    previous: tuple[int, int, int] | None = None

    for seq, start_ms, end_ms in rows:
        if seq < 1:
            issues.append(TimelineIssue('seq_not_positive', seq, f'seq must be >= 1, got {seq}'))
        if start_ms < 0:
            issues.append(
                TimelineIssue('start_negative', seq, f'start_ms must be >= 0, got {start_ms}')
            )
        if start_ms >= end_ms:
            issues.append(
                TimelineIssue(
                    'start_not_before_end',
                    seq,
                    f'start_ms={start_ms} is not before end_ms={end_ms}',
                )
            )

        if previous is not None:
            prev_seq, prev_start_ms, prev_end_ms = previous
            if seq == prev_seq:
                issues.append(
                    TimelineIssue('duplicate_seq', seq, f'seq {seq} appears more than once')
                )
            elif start_ms < prev_start_ms:
                issues.append(
                    TimelineIssue(
                        'time_reversed',
                        seq,
                        f'seq {seq} starts at {start_ms} ms, before seq {prev_seq} at {prev_start_ms} ms',
                    )
                )
            else:
                overlap_ms = prev_end_ms - start_ms
                if overlap_ms > 0:
                    max_overlap_ms = max(max_overlap_ms, overlap_ms)
                if overlap_ms > MAX_ADJACENT_OVERLAP_MS:
                    issues.append(
                        TimelineIssue(
                            'overlap_exceeds_limit',
                            seq,
                            f'seq {seq} overlaps seq {prev_seq} by {overlap_ms} ms '
                            f'(limit {MAX_ADJACENT_OVERLAP_MS} ms)',
                        )
                    )
        previous = (seq, start_ms, end_ms)

    return TimelineReport(
        ok=not issues,
        segment_count=len(rows),
        max_overlap_ms=max_overlap_ms,
        issues=tuple(issues),
    )


class TimelineValidationError(ValueError):
    '''Raised by validate_timeline_or_raise when the report is not ok.'''

    def __init__(self, report: TimelineReport) -> None:
        self.report = report
        codes = ', '.join(report.codes) or 'unknown'
        super().__init__(f'timeline validation failed: {codes}')


def validate_timeline_or_raise(segments: Iterable[Any]) -> TimelineReport:
    '''Return the report, or raise TimelineValidationError when it is not ok.'''

    report = validate_timeline(segments)
    if not report.ok:
        raise TimelineValidationError(report)
    return report
