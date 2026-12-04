'''Service helpers implementing the transcript revision workflow.

The writable text of a segment is text; raw_text is never updated. Each manual
save appends one ip_transcript_revisions row and bumps ip_transcripts.version,
which is the 'every manual save +1' rule from the specification.
'''

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.models import IpSegment, IpTranscript, IpTranscriptRevision


def _bump_version(session: Session, segment: IpSegment) -> int:
    transcript = segment.transcript
    if transcript is None:
        transcript = session.get(IpTranscript, segment.transcript_id)
    if transcript is None:
        raise ValueError('segment has no transcript')
    transcript.version = transcript.version + 1
    return transcript.version


def record_text_edit(
    session: Session,
    segment: IpSegment,
    new_text: str,
    *,
    editor_id: uuid.UUID | None = None,
) -> IpTranscriptRevision | None:
    '''Apply a manual text correction and append its audit row.

    Returns None when new_text equals the current text (a no-op save does not
    bump the transcript version and does not create a revision).
    '''

    if new_text == segment.text:
        return None
    before_value = segment.text
    segment.text = new_text
    segment.edited = True
    version = _bump_version(session, segment)
    revision = IpTranscriptRevision(
        org_id=segment.org_id,
        site_id=segment.site_id,
        segment_id=segment.id,
        field='text',
        before_value=before_value,
        after_value=new_text,
        editor_id=editor_id,
        transcript_version=version,
        created_by=editor_id,
    )
    session.add(revision)
    return revision


def record_speaker_change(
    session: Session,
    segment: IpSegment,
    new_speaker_id: uuid.UUID | None,
    *,
    editor_id: uuid.UUID | None = None,
) -> IpTranscriptRevision | None:
    '''Reassign the speaker of a segment and append its audit row.'''

    if new_speaker_id == segment.speaker_id:
        return None
    before_value = str(segment.speaker_id) if segment.speaker_id is not None else None
    segment.speaker_id = new_speaker_id
    version = _bump_version(session, segment)
    revision = IpTranscriptRevision(
        org_id=segment.org_id,
        site_id=segment.site_id,
        segment_id=segment.id,
        field='speaker_id',
        before_value=before_value,
        after_value=str(new_speaker_id) if new_speaker_id is not None else None,
        editor_id=editor_id,
        transcript_version=version,
        created_by=editor_id,
    )
    session.add(revision)
    return revision
