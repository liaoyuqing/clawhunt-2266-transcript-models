'''ORM models for transcripts, speakers, segments and revision history.'''

from __future__ import annotations

import uuid

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    event,
)
from sqlalchemy import inspect
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship, Session
from sqlalchemy.orm.attributes import NEVER_SET, NO_VALUE

from app.models.base import AuditMixin, Base
from app.models.errors import ImmutableFieldError


class IpTranscript(Base, AuditMixin):
    '''One transcription job (and its current revision) for an audio file.'''

    __tablename__ = 'ip_transcripts'

    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    audio_file_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    engine: Mapped[str] = mapped_column(String(64), nullable=False)
    language: Mapped[str] = mapped_column(
        String(16), nullable=False, default='zh', server_default='zh'
    )
    version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default='1'
    )
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default='pending', server_default='pending'
    )
    char_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default='0'
    )
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)

    speakers: Mapped[list[IpSpeaker]] = relationship(
        back_populates='transcript',
        cascade='all, delete-orphan',
        passive_deletes=True,
    )
    segments: Mapped[list[IpSegment]] = relationship(
        back_populates='transcript',
        cascade='all, delete-orphan',
        passive_deletes=True,
    )

    __table_args__ = (
        CheckConstraint('version >= 1', name='version_positive'),
        CheckConstraint('char_count >= 0', name='char_count_non_negative'),
        CheckConstraint(
            "status IN ('pending', 'running', 'done', 'failed')",
            name='status_allowed',
        ),
    )


class IpSpeaker(Base, AuditMixin):
    '''A speaker label produced by the engine, with the role a human assigned.'''

    __tablename__ = 'ip_speakers'

    transcript_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey('ip_transcripts.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )
    label: Mapped[str] = mapped_column(String(64), nullable=False)
    role: Mapped[str] = mapped_column(
        String(16), nullable=False, default='unknown', server_default='unknown'
    )
    display_name: Mapped[str | None] = mapped_column(String(128), nullable=True)

    transcript: Mapped[IpTranscript] = relationship(back_populates='speakers')
    segments: Mapped[list[IpSegment]] = relationship(back_populates='speaker')

    __table_args__ = (
        UniqueConstraint('transcript_id', 'label'),
        CheckConstraint(
            "role IN ('host', 'guest', 'audience', 'unknown')",
            name='role_allowed',
        ),
    )


class IpSegment(Base, AuditMixin):
    '''One timed segment of a transcript.

    raw_text is write-once: it keeps whatever the engine produced. Every human
    edit goes to text (plus a row in ip_transcript_revisions), so the original
    output can always be audited.
    '''

    __tablename__ = 'ip_segments'

    transcript_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey('ip_transcripts.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    speaker_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey('ip_speakers.id', ondelete='SET NULL'),
        nullable=True,
        index=True,
    )
    start_ms: Mapped[int] = mapped_column(BigInteger, nullable=False)
    end_ms: Mapped[int] = mapped_column(BigInteger, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False, default='', server_default='')
    raw_text: Mapped[str] = mapped_column(Text, nullable=False)
    confidence: Mapped[float | None] = mapped_column(Numeric(4, 3), nullable=True)
    auto_modified: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default='false'
    )
    edited: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default='false'
    )

    transcript: Mapped[IpTranscript] = relationship(back_populates='segments')
    speaker: Mapped[IpSpeaker | None] = relationship(back_populates='segments')
    revisions: Mapped[list[IpTranscriptRevision]] = relationship(
        back_populates='segment',
        cascade='all, delete-orphan',
        passive_deletes=True,
    )

    __table_args__ = (
        UniqueConstraint('transcript_id', 'seq'),
        CheckConstraint('seq >= 1', name='seq_positive'),
        CheckConstraint('start_ms >= 0', name='start_ms_non_negative'),
        CheckConstraint('start_ms < end_ms', name='start_before_end'),
        CheckConstraint(
            'confidence IS NULL OR (confidence >= 0 AND confidence <= 1)',
            name='confidence_range',
        ),
    )


class IpTranscriptRevision(Base, AuditMixin):
    '''Append-only audit row for one manual change of a segment field.'''

    __tablename__ = 'ip_transcript_revisions'

    segment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey('ip_segments.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )
    field: Mapped[str] = mapped_column(String(16), nullable=False)
    before_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    after_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    editor_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    transcript_version: Mapped[int] = mapped_column(Integer, nullable=False)

    segment: Mapped[IpSegment] = relationship(back_populates='revisions')

    __table_args__ = (
        CheckConstraint("field IN ('text', 'speaker_id')", name='field_allowed'),
        CheckConstraint('transcript_version >= 1', name='transcript_version_positive'),
    )


@event.listens_for(IpSegment.raw_text, 'set', retval=True, active_history=True)
def _raw_text_is_write_once(target, value, oldvalue, initiator):
    '''Reject any attempt to overwrite raw_text on an existing segment.'''

    if oldvalue in (NEVER_SET, NO_VALUE):
        return value
    if value == oldvalue:
        return value
    raise ImmutableFieldError('raw_text', 'IpSegment')


@event.listens_for(Session, 'before_flush')
def _reject_raw_text_on_flush(session, flush_context, instances):
    '''Second line of defence: refuse a flush that would modify raw_text.'''

    for obj in session.dirty:
        if not isinstance(obj, IpSegment):
            continue
        if inspect(obj).attrs.raw_text.history.has_changes():
            raise ImmutableFieldError('raw_text', 'IpSegment')
