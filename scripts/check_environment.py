'''Print the toolchain and database versions this delivery was verified against.'''

from __future__ import annotations

import os
import platform

import alembic
import psycopg
import sqlalchemy
from sqlalchemy import create_engine, text


def main() -> None:
    print('python: ' + platform.python_version())
    print('platform: ' + platform.platform())
    print('sqlalchemy: ' + sqlalchemy.__version__)
    print('alembic: ' + alembic.__version__)
    print('psycopg: ' + psycopg.__version__)

    url = os.environ.get('DATABASE_URL', '').strip()
    if not url:
        raise SystemExit('DATABASE_URL is not set')
    engine = create_engine(url)
    try:
        with engine.connect() as conn:
            print('server: ' + conn.execute(text('select version()')).scalar_one().split(',')[0])
            print('database: ' + conn.execute(text('select current_database()')).scalar_one())
    finally:
        engine.dispose()


if __name__ == '__main__':
    main()
