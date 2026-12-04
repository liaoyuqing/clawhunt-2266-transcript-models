"""Offline self-check for AC3 (timeline rules) and AC4 (ORM raw_text immutability).

This script runs without a database: it imports the application modules and
exercises them in memory. It does not prove the database-level guarantees
(the CHECK constraint ck_ip_segments_start_before_end and the raw_text trigger);
those still need the PostgreSQL 16 test suite in tests/.

Usage (from the repository root):

    python examples/offline_check.py

Exit code 0 means every case matched its expected verdict.
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.models.errors import ImmutableFieldError  # noqa: E402
from app.models.transcript import IpSegment  # noqa: E402
from app.services.timeline import validate_timeline  # noqa: E402

# name, rows as (seq, start_ms, end_ms), expected ok, expected max_overlap_ms,
# expected issue codes in report order.
CASES = [
    (
        'normal_gap_legal',
        [(1, 0, 2000), (2, 2100, 4000)],
        True,
        0,
        (),
    ),
    (
        'overlap_250',
        [(1, 0, 2000), (2, 1750, 3500)],
        False,
        250,
        ('overlap_exceeds_limit',),
    ),
    (
        'time_reversed',
        [(1, 5000, 7000), (2, 3000, 4800)],
        False,
        0,
        ('time_reversed',),
    ),
    (
        'overlap_200_exact',
        [(1, 0, 2000), (2, 1800, 3000)],
        True,
        200,
        (),
    ),
    (
        'overlap_201',
        [(1, 0, 2000), (2, 1799, 3000)],
        False,
        201,
        ('overlap_exceeds_limit',),
    ),
]


def _codes_text(codes: tuple[str, ...]) -> str:
    return ','.join(codes) if codes else '-'


def check_timeline_cases() -> int:
    failures = 0
    for name, rows, expected_ok, expected_overlap, expected_codes in CASES:
        segments = [
            {'seq': seq, 'start_ms': start_ms, 'end_ms': end_ms}
            for seq, start_ms, end_ms in rows
        ]
        report = validate_timeline(segments)
        print(
            f'CASE={name} ok={report.ok} '
            f'max_overlap_ms={report.max_overlap_ms} codes={_codes_text(report.codes)}'
        )
        if (
            report.ok != expected_ok
            or report.max_overlap_ms != expected_overlap
            or report.codes != expected_codes
        ):
            failures += 1
            print(
                f'CASE={name} EXPECTED ok={expected_ok} '
                f'max_overlap_ms={expected_overlap} codes={_codes_text(expected_codes)}'
            )
    return failures


def check_raw_text_immutability() -> int:
    failures = 0
    segment = IpSegment()
    segment.raw_text = 'engine output'
    try:
        segment.raw_text = 'human rewrite'
    except ImmutableFieldError as exc:
        print(f'AC4 ORM immutability: PASS ({exc})')
    else:
        print('AC4 ORM immutability: FAIL (a changed raw_text was accepted)')
        failures += 1

    try:
        segment.raw_text = 'engine output'
    except ImmutableFieldError:
        print('AC4 ORM same-value reassignment: FAIL (raised ImmutableFieldError)')
        failures += 1
    else:
        print('AC4 ORM same-value reassignment: PASS (no error)')
    return failures


def main() -> int:
    failures = check_timeline_cases()
    failures += check_raw_text_immutability()
    if failures:
        print(f'OFFLINE RESULT: FAIL ({failures} mismatched case(s))')
        return 1
    print('OFFLINE RESULT: PASS')
    return 0


if __name__ == '__main__':
    sys.exit(main())
