'''Shared pytest fixtures.

The suite runs against a real PostgreSQL 16 database: SQLite cannot enforce the
CHECK constraints or the plpgsql trigger this module relies on, so a missing
DATABASE_URL aborts the run instead of silently passing on a weaker engine.
'''

from __future__ import annotations

import os
import sys
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.models import IpSegment, IpSpeaker, IpTranscript  # noqa: E402

ALL_TABLES = (
    'ip_transcript_revisions',
    'ip_segments',
    'ip_speakers',
    'ip_transcripts',
)


def pytest_configure(config: pytest.Config) -> None:
    if not os.environ.get('DATABASE_URL', '').strip():
        raise pytest.UsageError(
            'DATABASE_URL is not set: point it at an empty PostgreSQL 16 database. '
            'This suite refuses to fall back to SQLite.'
        )


@pytest.fixture(scope='session')
def database_url() -> str:
    return os.environ['DATABASE_URL']


@pytest.fixture(scope='session')
def engine(database_url: str) -> Iterator[Engine]:
    eng = create_engine(database_url, pool_pre_ping=True, future=True)
    try:
        with eng.connect() as conn:
            version = conn.execute(text('SELECT version()')).scalar_one()
        if 'PostgreSQL 16' not in version:
            pytest.exit('expected PostgreSQL 16, server reports: ' + version, returncode=2)
        yield eng
    finally:
        eng.dispose()


@pytest.fixture(scope='session')
def alembic_config() -> Config:
    cfg = Config(str(PROJECT_ROOT / 'alembic.ini'))
    cfg.set_main_option('script_location', str(PROJECT_ROOT / 'alembic'))
    return cfg


@pytest.fixture(scope='session', autouse=True)
def schema_at_head(alembic_config: Config) -> Iterator[None]:
    '''Make sure every test starts from the migrated schema.'''

    command.upgrade(alembic_config, 'head')
    yield


@pytest.fixture()
def session(engine: Engine) -> Iterator[Session]:
    factory = sessionmaker(bind=engine, expire_on_commit=False, future=True)
    with factory() as db:
        try:
            yield db
        finally:
            db.rollback()
    with engine.begin() as conn:
        conn.execute(text('TRUNCATE TABLE ' + ', '.join(ALL_TABLES) + ' RESTART IDENTITY CASCADE'))


@pytest.fixture()
def transcript(session: Session) -> IpTranscript:
    obj = IpTranscript(
        org_id=uuid.uuid4(),
        site_id=uuid.uuid4(),
        project_id=uuid.uuid4(),
        engine='whisper-large-v3',
        status='done',
        char_count=42,
    )
    session.add(obj)
    session.commit()
    return obj


@pytest.fixture()
def make_segment(session: Session, transcript: IpTranscript):
    def _make(**overrides):
        values = {
            'org_id': transcript.org_id,
            'site_id': transcript.site_id,
            'transcript_id': transcript.id,
            'seq': 1,
            'start_ms': 0,
            'end_ms': 1000,
            'text': 'hello world',
            'raw_text': 'hello world',
        }
        values.update(overrides)
        obj = IpSegment(**values)
        session.add(obj)
        session.commit()
        return obj

    return _make


@pytest.fixture()
def speaker(session: Session, transcript: IpTranscript) -> IpSpeaker:
    obj = IpSpeaker(
        org_id=transcript.org_id,
        site_id=transcript.site_id,
        transcript_id=transcript.id,
        label='SPK_0',
        role='host',
        display_name='Host',
    )
    session.add(obj)
    session.commit()
    return obj
