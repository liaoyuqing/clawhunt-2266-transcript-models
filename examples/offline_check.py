"""Offline self-check for AC2 (CHECK constraint), AC3 (timeline rules) and AC4 (raw_text immutability).

Everything here runs without PostgreSQL:

* AC2 uses an in-memory SQLite database created from Base.metadata, so the same
  CheckConstraint ck_ip_segments_start_before_end is compiled into the DDL and
  SQLite enforces it. PostgreSQL 16 remains the target database; the PG tests in
  tests/ prove the identical constraint there.
* AC3 calls app/services/timeline.py directly.
* AC4 assigns raw_text on an unbound ORM instance (no Session, no connection).

Usage (from the repository root):

    python examples/offline_check.py

Every row prints CASE/EXPECT/ACTUAL; exit code 0 means all of them PASS.
"""

from __future__ import annotations

import sys
import uuid
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.exc import IntegrityError  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.models.base import Base  # noqa: E402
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


def _verdict(ok: bool, overlap: int, codes: tuple[str, ...]) -> str:
    return f'ok={ok},max_overlap_ms={overlap},codes={_codes_text(codes)}'


def _row(name: str, expect: str, actual: str) -> bool:
    passed = expect == actual
    print(
        f'CASE={name} EXPECT={expect} ACTUAL={actual} '
        f'RESULT={"PASS" if passed else "FAIL"}'
    )
    return passed


def check_timeline_cases() -> int:
    failures = 0
    for name, rows, expected_ok, expected_overlap, expected_codes in CASES:
        segments = [
            {'seq': seq, 'start_ms': start_ms, 'end_ms': end_ms}
            for seq, start_ms, end_ms in rows
        ]
        report = validate_timeline(segments)
        expect = _verdict(expected_ok, expected_overlap, expected_codes)
        actual = _verdict(report.ok, report.max_overlap_ms, report.codes)
        if not _row(name, expect, actual):
            failures += 1
    return failures


def _insert_segment(engine, start_ms: int, end_ms: int) -> str:
    session = Session(engine)
    try:
        session.add(
            IpSegment(
                org_id=uuid.uuid4(),
                transcript_id=uuid.uuid4(),
                seq=1,
                start_ms=start_ms,
                end_ms=end_ms,
                raw_text='engine output',
            )
        )
        session.commit()
        return 'stored'
    except IntegrityError:
        session.rollback()
        return 'IntegrityError'
    finally:
        session.close()


def check_sqlite_check_constraint() -> int:
    failures = 0
    engine = create_engine('sqlite://')
    Base.metadata.create_all(engine)
    with engine.connect() as connection:
        ddl = connection.execute(
            text("select sql from sqlite_master where type='table' and name='ip_segments'")
        ).scalar()
    name_visible = bool(ddl) and 'ck_ip_segments_start_before_end' in ddl
    if not _row(
        'ac2_sqlite_constraint_name',
        'ck_ip_segments_start_before_end visible',
        'ck_ip_segments_start_before_end visible' if name_visible else 'missing',
    ):
        failures += 1

    for name, start_ms, end_ms in (
        ('ac2_sqlite_start_equal_end', 2000, 2000),
        ('ac2_sqlite_start_after_end', 3000, 2000),
    ):
        actual = _insert_segment(engine, start_ms, end_ms)
        if not _row(name, 'IntegrityError', actual):
            failures += 1

    actual = _insert_segment(engine, 0, 2000)
    if not _row('ac2_sqlite_valid_row', 'stored', actual):
        failures += 1

    engine.dispose()
    return failures


def check_raw_text_immutability() -> int:
    failures = 0
    segment = IpSegment()
    segment.raw_text = 'engine output'
    try:
        segment.raw_text = 'human rewrite'
    except ImmutableFieldError:
        actual = 'ImmutableFieldError'
    else:
        actual = 'accepted'
    if not _row('ac4_orm_assignment', 'ImmutableFieldError', actual):
        failures += 1

    try:
        segment.raw_text = 'engine output'
    except ImmutableFieldError:
        actual = 'ImmutableFieldError'
    else:
        actual = 'no error'
    if not _row('ac4_same_value', 'no error', actual):
        failures += 1
    return failures


def main() -> int:
    print('AC2 CHECK constraint (in-memory SQLite, no PostgreSQL):')
    failures = check_sqlite_check_constraint()
    print('AC3 timeline rules (app/services/timeline.py):')
    failures += check_timeline_cases()
    print('AC4 raw_text immutability (unbound ORM instance, no Session):')
    failures += check_raw_text_immutability()
    if failures:
        print(f'OFFLINE RESULT: FAIL ({failures} mismatched case(s))')
        return 1
    print('OFFLINE RESULT: PASS')
    return 0


if __name__ == '__main__':
    sys.exit(main())
