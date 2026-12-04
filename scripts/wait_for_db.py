"""Wait until the database in DATABASE_URL accepts connections.

Used by the Docker one-command flow. The connection string is read from the
environment only; the password is never printed.

    python scripts/wait_for_db.py

Exits 0 as soon as a connection succeeds, 1 after WAIT_FOR_DB_TIMEOUT seconds
(default 60).
"""

from __future__ import annotations

import os
import sys
import time

import psycopg


def main() -> int:
    url = os.environ.get('DATABASE_URL')
    if not url:
        print('DATABASE_URL is not set')
        return 1
    dsn = url.replace('postgresql+psycopg://', 'postgresql://', 1).replace(
        'postgresql+asyncpg://', 'postgresql://', 1
    )
    timeout = float(os.environ.get('WAIT_FOR_DB_TIMEOUT', '60'))
    deadline = time.monotonic() + timeout
    attempt = 0
    while time.monotonic() < deadline:
        attempt += 1
        try:
            with psycopg.connect(dsn, connect_timeout=3):
                print(f'database is ready after {attempt} attempt(s)')
                return 0
        except Exception as exc:  # noqa: BLE001 - retry on any connection error
            print(f'attempt {attempt}: {type(exc).__name__}')
            time.sleep(1)
    print(f'database was not ready within {timeout:g}s')
    return 1


if __name__ == '__main__':
    sys.exit(main())
