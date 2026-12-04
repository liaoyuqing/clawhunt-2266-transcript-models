'''Database-level constraints of the transcription tables.'''

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import IpSegment, IpSpeaker, IpTranscript


def _assert_violation(exc: IntegrityError, sqlstate: str, constraint: str) -> None:
    assert exc.orig is not None
    assert exc.orig.sqlstate == sqlstate, str(exc.orig)
    assert constraint in str(exc.orig), str(exc.orig)


def test_segment_with_start_before_end_is_stored(session: Session, make_segment) -> None:
    segment = make_segment(seq=1, start_ms=0, end_ms=1200)
    stored = session.get(IpSegment, segment.id)
    assert stored is not None
    assert (stored.start_ms, stored.end_ms) == (0, 1200)


def test_segment_with_start_equal_to_end_is_rejected(
    session: Session, transcript: IpTranscript
) -> None:
    segment = IpSegment(
        org_id=transcript.org_id,
        transcript_id=transcript.id,
        seq=2,
        start_ms=1500,
        end_ms=1500,
        text='same instant',
        raw_text='same instant',
    )
    session.add(segment)
    with pytest.raises(IntegrityError) as excinfo:
        session.flush()
    _assert_violation(excinfo.value, '23514', 'ck_ip_segments_start_before_end')
    session.rollback()

    stored = session.execute(select(func.count()).select_from(IpSegment)).scalar_one()
    assert stored == 0


def test_segment_with_start_after_end_is_rejected(
    session: Session, transcript: IpTranscript
) -> None:
    segment = IpSegment(
        org_id=transcript.org_id,
        transcript_id=transcript.id,
        seq=3,
        start_ms=4000,
        end_ms=2500,
        raw_text='backwards',
    )
    session.add(segment)
    with pytest.raises(IntegrityError) as excinfo:
        session.flush()
    _assert_violation(excinfo.value, '23514', 'ck_ip_segments_start_before_end')
    session.rollback()


def test_seq_is_unique_inside_one_transcript(session: Session, make_segment) -> None:
    first = make_segment(seq=1, start_ms=0, end_ms=900)
    segment = IpSegment(
        org_id=first.org_id,
        transcript_id=first.transcript_id,
        seq=1,
        start_ms=900,
        end_ms=1800,
        raw_text='second one',
    )
    session.add(segment)
    with pytest.raises(IntegrityError) as excinfo:
        session.flush()
    _assert_violation(excinfo.value, '23505', 'uq_ip_segments_transcript_id_seq')
    session.rollback()


def test_seq_must_start_at_one_or_more(session: Session, transcript: IpTranscript) -> None:
    segment = IpSegment(
        org_id=transcript.org_id,
        transcript_id=transcript.id,
        seq=0,
        start_ms=0,
        end_ms=100,
        raw_text='zero seq',
    )
    session.add(segment)
    with pytest.raises(IntegrityError) as excinfo:
        session.flush()
    _assert_violation(excinfo.value, '23514', 'ck_ip_segments_seq_positive')
    session.rollback()


def test_confidence_must_stay_between_zero_and_one(
    session: Session, transcript: IpTranscript
) -> None:
    segment = IpSegment(
        org_id=transcript.org_id,
        transcript_id=transcript.id,
        seq=1,
        start_ms=0,
        end_ms=100,
        raw_text='too confident',
        confidence=1.5,
    )
    session.add(segment)
    with pytest.raises(IntegrityError) as excinfo:
        session.flush()
    _assert_violation(excinfo.value, '23514', 'ck_ip_segments_confidence_range')
    session.rollback()


def test_transcript_status_is_an_enum(session: Session) -> None:
    transcript = IpTranscript(
        org_id=uuid.uuid4(),
        project_id=uuid.uuid4(),
        engine='whisper-large-v3',
        status='queued',
    )
    session.add(transcript)
    with pytest.raises(IntegrityError) as excinfo:
        session.flush()
    _assert_violation(excinfo.value, '23514', 'ck_ip_transcripts_status_allowed')
    session.rollback()


def test_speaker_role_is_an_enum(session: Session, transcript: IpTranscript) -> None:
    speaker = IpSpeaker(
        org_id=transcript.org_id,
        transcript_id=transcript.id,
        label='SPK_1',
        role='narrator',
    )
    session.add(speaker)
    with pytest.raises(IntegrityError) as excinfo:
        session.flush()
    _assert_violation(excinfo.value, '23514', 'ck_ip_speakers_role_allowed')
    session.rollback()


def test_speaker_label_is_unique_inside_one_transcript(
    session: Session, transcript: IpTranscript, speaker: IpSpeaker
) -> None:
    duplicate = IpSpeaker(
        org_id=transcript.org_id,
        transcript_id=transcript.id,
        label=speaker.label,
        role='guest',
    )
    session.add(duplicate)
    with pytest.raises(IntegrityError) as excinfo:
        session.flush()
    _assert_violation(excinfo.value, '23505', 'uq_ip_speakers_transcript_id_label')
    session.rollback()


def test_soft_delete_keeps_the_row_and_hides_it_from_active(
    session: Session, make_segment
) -> None:
    segment = make_segment(seq=1)
    segment.soft_delete()
    session.commit()

    assert segment.deleted_at is not None
    assert segment.is_deleted is True
    assert session.get(IpSegment, segment.id) is not None
    active_rows = session.execute(IpSegment.active()).scalars().all()
    assert active_rows == []


def test_defaults_match_the_specification(session: Session, transcript: IpTranscript) -> None:
    assert transcript.language == 'zh'
    assert transcript.version == 1
    assert transcript.status == 'done'

    segment = IpSegment(
        org_id=transcript.org_id,
        transcript_id=transcript.id,
        seq=1,
        start_ms=0,
        end_ms=100,
        raw_text='defaults',
    )
    session.add(segment)
    session.commit()
    assert segment.text == ''
    assert segment.auto_modified is False
    assert segment.edited is False
    assert segment.confidence is None
