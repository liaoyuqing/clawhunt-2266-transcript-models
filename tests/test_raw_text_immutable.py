'''raw_text is write-once: the ORM rejects changes and the database backs it.'''

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.models import (
    ImmutableFieldError,
    IpSegment,
    IpSpeaker,
    IpTranscript,
    IpTranscriptRevision,
)
from app.services.editing import record_speaker_change, record_text_edit


def test_raw_text_is_stored_on_insert(session: Session, make_segment) -> None:
    segment = make_segment(raw_text='engine output')
    session.expire_all()

    stored = session.get(IpSegment, segment.id)
    assert stored is not None
    assert stored.raw_text == 'engine output'


def test_assigning_raw_text_on_a_persisted_segment_is_rejected(
    session: Session, make_segment
) -> None:
    segment = make_segment(raw_text='engine output')

    with pytest.raises(ImmutableFieldError) as excinfo:
        segment.raw_text = 'tampered'

    assert 'IpSegment.raw_text is immutable' in str(excinfo.value)
    assert segment.raw_text == 'engine output'
    session.rollback()

    session.expire_all()
    assert session.get(IpSegment, segment.id).raw_text == 'engine output'


def test_assigning_the_same_value_is_a_no_op(session: Session, make_segment) -> None:
    segment = make_segment(raw_text='engine output')

    segment.raw_text = 'engine output'
    session.commit()

    assert segment.raw_text == 'engine output'


def test_bulk_update_is_rejected_by_the_database_trigger(
    session: Session, make_segment
) -> None:
    segment = make_segment(raw_text='engine output')

    with pytest.raises(DBAPIError) as excinfo:
        session.execute(
            update(IpSegment)
            .where(IpSegment.id == segment.id)
            .values(raw_text='tampered')
        )

    assert 'ip_segments.raw_text is immutable' in str(excinfo.value)
    session.rollback()

    session.expire_all()
    assert session.get(IpSegment, segment.id).raw_text == 'engine output'


def test_text_edit_records_a_revision_and_bumps_the_version(
    session: Session, make_segment
) -> None:
    segment = make_segment(text='Hello wrld', raw_text='Hello wrld')
    editor = uuid.uuid4()

    revision = record_text_edit(session, segment, 'Hello world', editor_id=editor)
    session.commit()

    transcript = session.get(IpTranscript, segment.transcript_id)
    assert transcript.version == 2
    assert segment.text == 'Hello world'
    assert segment.raw_text == 'Hello wrld'
    assert segment.edited is True
    assert revision is not None
    assert revision.field == 'text'
    assert revision.before_value == 'Hello wrld'
    assert revision.after_value == 'Hello world'
    assert revision.transcript_version == 2
    assert revision.editor_id == editor


def test_a_no_op_text_edit_does_not_create_a_revision(
    session: Session, make_segment
) -> None:
    segment = make_segment(text='already right', raw_text='already right')

    assert record_text_edit(session, segment, 'already right') is None
    session.commit()
    assert session.get(IpTranscript, segment.transcript_id).version == 1
    revision_count = session.execute(
        select(func.count()).select_from(IpTranscriptRevision)
    ).scalar_one()
    assert revision_count == 0


def test_speaker_change_records_a_revision(
    session: Session, make_segment, speaker: IpSpeaker
) -> None:
    segment = make_segment(seq=2, raw_text='with speaker')

    revision = record_speaker_change(session, segment, speaker.id)
    session.commit()

    transcript = session.get(IpTranscript, segment.transcript_id)
    assert transcript.version == 2
    assert segment.speaker_id == speaker.id
    assert revision is not None
    assert revision.field == 'speaker_id'
    assert revision.before_value is None
    assert revision.after_value == str(speaker.id)
    assert revision.transcript_version == 2


def test_revisions_are_cascade_deleted_with_the_segment(
    session: Session, make_segment
) -> None:
    segment = make_segment(raw_text='revision owner')
    revision = record_text_edit(session, segment, 'revised once')
    session.commit()
    assert revision is not None
    revision_id = revision.id
    segment_id = segment.id

    session.delete(segment)
    session.commit()
    session.expire_all()

    assert session.get(IpTranscriptRevision, revision_id) is None
    assert session.get(IpSegment, segment_id) is None
