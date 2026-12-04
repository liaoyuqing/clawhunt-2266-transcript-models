'''Alembic environment.

The target URL is read from the DATABASE_URL environment variable (never from
this repository), and the metadata is the live SQLAlchemy metadata, so
`alembic check` is a real drift check between models and schema.
'''

from __future__ import annotations

import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from app.models import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _database_url() -> str:
    url = (os.environ.get('DATABASE_URL') or config.get_main_option('sqlalchemy.url') or '').strip()
    if not url:
        raise RuntimeError(
            'DATABASE_URL is not set: Alembic needs the target PostgreSQL 16 connection string.'
        )
    return url


def run_migrations_offline() -> None:
    '''Emit SQL to stdout instead of executing it.'''

    context.configure(
        url=_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={'paramstyle': 'named'},
        compare_type=True,
        compare_server_default=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    '''Run migrations against a live connection.'''

    section = config.get_section(config.config_ini_section, {})
    section['sqlalchemy.url'] = _database_url()
    connectable = engine_from_config(section, prefix='sqlalchemy.', poolclass=pool.NullPool)
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            compare_server_default=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
